"""Run the public workflow endpoints against a disposable SQLite project."""
import io
import tempfile
import time
import unittest
import zipfile
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from pypdf import PdfWriter

from backend.main import app
from backend.routers.projects import progress


class ProjectFlowTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch("backend.database.DB_PATH", root / "test.db"))
        for name in ("main.SESSIONS_DIR", "routers.stage1_search.UPLOAD_DIR",
                     "routers.stage2_analysis.SESSIONS_DIR", "routers.stage3_proposal.SESSIONS_DIR",
                     "routers.stage4_experiment.SESSIONS_DIR", "routers.stage5_writing.SESSIONS_DIR"):
            stack.enter_context(patch("backend." + name, root))
        self.client = stack.enter_context(TestClient(app))
        self.sid = self.client.post("/api/session/create", json={"name": "研究测试"}).json()["session_id"]
        self.project = "/api/projects/" + self.sid

    def job(self, stage, endpoint, service, result, payload=None):
        url = f"/api/stage{stage}/{self.sid}/{endpoint}"
        with patch("backend.routers." + service, new_callable=AsyncMock, return_value=result):
            response = self.client.post(url, json=payload or {})
            self.assertEqual(response.status_code, 200, response.text)
            job = response.json()["job_id"]
            for _ in range(100):
                status = self.client.get(f"{url}/{job}/status").json()
                if status["status"] not in ("pending", "running"):
                    break
                time.sleep(0.02)
            self.assertEqual(status["status"], "completed", status)
            self.assertEqual(self.client.get(f"{url}/{job}/result").status_code, 200)

    def test_upload_to_peer_review_and_reselection(self):
        pdf = io.BytesIO()
        writer = PdfWriter()
        writer.add_blank_page(width=200, height=200)
        writer.write(pdf)
        files = [("files", ("paper.pdf", pdf.getvalue(), "application/pdf"))] * 2
        files.append(("files", ("bad.pdf", b"invalid", "application/pdf")))
        first = "/api/stage1/" + self.sid
        upload = self.client.post(first + "/upload", files=files).json()
        self.assertEqual(upload["rejected"], ["bad.pdf"])
        papers = upload["papers"]
        self.assertNotEqual(papers[0]["pdf_path"], papers[1]["pdf_path"])
        path = Path(papers[0]["pdf_path"])
        self.assertEqual(self.client.get(f"/api/sessions/{self.sid}/files/uploaded_papers/{path.name}").content,
                         pdf.getvalue())
        select = first + "/select-papers"
        self.assertEqual(self.client.post(select, json={"paper_ids": []}).status_code, 400)
        choice = {"paper_ids": [papers[0]["id"]]}
        self.assertTrue(self.client.post(select, json=choice).json()["changed"])
        self.job(2, "knowledge-graph", "stage2_analysis.extract_knowledge_graph", {"nodes": [{"id": "n"}], "edges": []})
        self.job(2, "literature-review", "stage2_analysis.generate_literature_review", "研究内容" * 40)
        gap, idea = {"title": "方向"}, {"title": "方法"}
        self.job(3, "research-gaps", "stage3_proposal.identify_research_gaps", [gap])
        self.job(3, "experiment-ideas", "stage3_proposal.generate_experiment_ideas", [idea], {"gap": gap})
        self.job(3, "research-proposal", "stage3_proposal.generate_research_proposal", "方案", {"idea": idea})
        fourth = "/api/stage4/" + self.sid
        self.assertEqual(self.client.post(fourth + "/experiment-plan").status_code, 409)
        self.client.post(f"/api/stage3/{self.sid}/research-proposal/approval").raise_for_status()
        self.job(4, "experiment-plan", "stage4_experiment.generate_experiment_plan", {"code": "print(1)"})
        manual = fourth + "/manual-result"
        output = {"output": "score = 1"}
        self.assertEqual(self.client.post(manual, json=output).status_code, 409)
        self.client.post(fourth + "/experiment-plan/approval").raise_for_status()
        self.assertEqual(self.client.post(manual, json={"output": " "}).status_code, 400)
        self.client.post(manual, json=output).raise_for_status()
        self.job(5, "outline", "stage5_writing.generate_outline", {"sections": [{"heading": "摘要"}]})
        self.job(5, "write-paper", "stage5_writing.write_full_paper", {"摘要": "正文"})
        self.job(5, "peer-review", "stage5_writing.peer_review_paper", {"overall_rating": "小修"})
        self.client.post(manual, json=output).raise_for_status()
        self.assertEqual(self.client.get("/api/projects").json()[0]["stage_status"]["5"], "completed")
        with zipfile.ZipFile(io.BytesIO(self.client.get(self.project + "/export").content)) as bundle:
            self.assertIn("正文", bundle.read("paper.md").decode())
            self.assertNotIn(str(path).encode(), bundle.read("references.json"))
        self.assertFalse(self.client.post(select, json=choice).json()["changed"])
        self.client.post(select, json={"paper_ids": [papers[1]["id"]]}).raise_for_status()
        project = self.client.get(self.project).json()
        self.assertEqual(project["current_stage"], 2)
        self.assertFalse(project["state"]["experiment_plan_approved"])
        self.assertFalse(project["state"]["final_paper_content"])

    def test_recovery_of_legacy_approval_and_failed_run(self):
        state = {"final_papers": [{"id": "p"}], "knowledge_graph": {"nodes": [1]},
                 "literature_review_content": "review", "research_proposal_content": "proposal",
                 "experiment_results": {"success": False}}
        self.assertEqual(progress({"state": state})["current_stage"], 4)
        state["experiment_results"]["success"] = True
        self.assertEqual(progress({"state": state})["current_stage"], 5)
        self.assertNotIn("research_proposal_approved", state)

