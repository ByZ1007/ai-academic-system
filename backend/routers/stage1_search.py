"""阶段一：论文搜索与下载 —— 路由端点"""

import asyncio
import os
import re
import json
import shutil
import uuid
import time
from pathlib import Path

from fastapi import APIRouter, UploadFile, File, Form
from fastapi.responses import JSONResponse

from ..config import MAX_UPLOAD_SIZE, SESSIONS_DIR
from ..database import get_session, update_session
from ..workflow_state import clear_downstream_state
from ..job_manager import job_manager
from ..services.paper_service import parse_pdf, search_arxiv, search_semantic_scholar, search_openalex, search_crossref, search_dblp, download_paper_pdf, correct_paper_metadata, find_paper_on_semantic_scholar, get_paper_references, get_paper_citations
from ..services.cluster_service import cluster_papers
from ..websocket.manager import ws_manager
from ..websocket.events import create_event

router = APIRouter()

# 上传目录
UPLOAD_DIR = SESSIONS_DIR


@router.post("/{session_id}/upload")
async def upload_papers(session_id: str, files: list[UploadFile] = File(...)):
    """
    上传 PDF 论文，解析元数据并返回论文列表。
    """
    session = await get_session(session_id)
    if not session:
        return JSONResponse({"error": "会话不存在"}, status_code=404)

    # 确保上传目录存在
    upload_dir = Path(UPLOAD_DIR) / session_id / "uploaded_papers"
    upload_dir.mkdir(parents=True, exist_ok=True)

    state = session.get("state", {})
    existing = state.get("uploaded_papers", [])
    papers = []
    rejected = []
    for file in files:
        name = Path((file.filename or "").replace("\\", "/")).name
        if not name.lower().endswith(".pdf") or ":" in name:
            rejected.append(name or "未命名文件")
            continue
        content = await file.read(MAX_UPLOAD_SIZE + 1)
        if len(content) > MAX_UPLOAD_SIZE or b"%PDF-" not in content[:1024]:
            rejected.append(name)
            continue

        paper_id = "up_" + uuid.uuid4().hex
        file_path = upload_dir / (paper_id + ".pdf")
        try:
            file_path.write_bytes(content)
            paper_data = await asyncio.to_thread(parse_pdf, str(file_path))
            if paper_data["title"] == paper_id:
                paper_data["title"] = Path(name).stem
            paper_data.update(id=paper_id, source="uploaded", selected=False,
                              pdf_path=str(file_path.resolve()), pdf_url="")
            papers.append(paper_data)
        except Exception:
            file_path.unlink(missing_ok=True)
            rejected.append(name)

    if not papers:
        return JSONResponse({"error": "请上传可解析、未加密且不超过 50 MB 的 PDF。"}, status_code=400)

    state["uploaded_papers"] = existing + papers
    await update_session(session_id, state=state)

    # 广播事件
    await ws_manager.broadcast(session_id, create_event(
        "progress", 1, "upload",
        f"上传完成：{len(papers)} 篇论文",
        {"count": len(papers)}
    ))

    return {"papers": papers, "total": len(papers), "rejected": rejected, "error": None}


@router.post("/{session_id}/verify-metadata")
async def verify_metadata(session_id: str, request: dict = {}):
    """使用 AI 检验并矫正已上传论文的元数据（可指定 paper_ids 只验证特定论文）"""
    session = await get_session(session_id)
    if not session:
        return JSONResponse({"error": "会话不存在"}, status_code=404)

    state = session.get("state", {})
    all_papers = state.get("uploaded_papers", [])
    paper_ids = request.get("paper_ids", [])

    # 筛选需要验证的论文
    if paper_ids:
        papers = [p for p in all_papers if p.get("id") in paper_ids and not p.get("metadata_verified")]
    else:
        papers = [p for p in all_papers if not p.get("metadata_verified")]

    async def _verify():
        corrected = []
        for i, p in enumerate(papers):
            label = f"AI 矫正元数据 ({i+1}/{len(papers)}): {p.get('title', '')[:50]}"
            job_manager.update_progress(job_id, int(i / len(papers) * 100), label)
            await ws_manager.broadcast(session_id, create_event(
                "progress", 1, "verify",
                f"AI 矫正元数据 ({i+1}/{len(papers)}): {p.get('title', '')[:50]}...",
                {"index": i + 1, "total": len(papers)}
            ))
            started = time.monotonic()
            task = asyncio.create_task(correct_paper_metadata(p, session_id=session_id))
            try:
                while not task.done():
                    done, _ = await asyncio.wait({task}, timeout=5)
                    if not done:
                        job_manager.update_progress(
                            job_id, int(i / len(papers) * 100),
                            f"{label} · 已等待 {int(time.monotonic() - started)} 秒（模型请求限时45秒）",
                        )
                result = await task
            finally:
                if not task.done():
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
            corrected.append(result)
            # Persist each completed paper so retries do not repay for earlier successes.
            s = await get_session(session_id)
            st = s.get("state", {})
            for current in st.get("uploaded_papers", []):
                if current["id"] == result["id"]:
                    current.update(result)
            await update_session(session_id, state=st)
            ok = result.get("metadata_verified", False)
            message = f"元数据 ({i+1}/{len(papers)}) {'矫正完成' if ok else '未完成，已保留原数据'}"
            job_manager.update_progress(job_id, int((i + 1) / len(papers) * 100), message)
            await ws_manager.broadcast(session_id, create_event(
                "progress" if ok else "error", 1, "verify", message,
                {"index": i + 1, "total": len(papers), "error": result.get("metadata_error", "")},
            ))
        return corrected

    job_id = await job_manager.create_job(_verify)
    return {"job_id": job_id, "total": len(papers)}


@router.get("/{session_id}/verify-metadata/{job_id}/status")
async def verify_status(session_id: str, job_id: str):
    return job_manager.get_status(job_id)


@router.get("/{session_id}/verify-metadata/{job_id}/result")
async def verify_result(session_id: str, job_id: str):
    r = job_manager.get_result(job_id)
    if r is None:
        return JSONResponse({"error": "任务未完成或不存在"}, status_code=404)
    return {"papers": r}


@router.post("/{session_id}/cluster")
async def trigger_clustering(session_id: str):
    """触发主题聚类，返回 job_id"""
    session = await get_session(session_id)
    if not session:
        return JSONResponse({"error": "会话不存在"}, status_code=404)

    state = session.get("state", {})
    papers = state.get("uploaded_papers", [])

    if len(papers) < 2:
        return JSONResponse({"error": "至少需要上传 2 篇论文才能进行聚类"}, status_code=400)

    async def _cluster():
        clusters = await cluster_papers(papers, session_id=session_id)
        # 更新状态
        s = await get_session(session_id)
        st = s.get("state", {})
        st["topic_clusters"] = clusters
        await update_session(session_id, state=st)
        return clusters

    job_id = await job_manager.create_job(_cluster)

    await ws_manager.broadcast(session_id, create_event(
        "progress", 1, "clustering",
        f"主题聚类任务已创建 (job: {job_id})",
        {"job_id": job_id, "paper_count": len(papers)}
    ))

    return {"job_id": job_id, "status": "pending"}


@router.get("/{session_id}/cluster/{job_id}/status")
async def get_cluster_status(session_id: str, job_id: str):
    """获取聚类任务状态"""
    return job_manager.get_status(job_id)


@router.get("/{session_id}/cluster/{job_id}/result")
async def get_cluster_result(session_id: str, job_id: str):
    """获取聚类结果"""
    result = job_manager.get_result(job_id)
    if result is None:
        return JSONResponse({"error": "任务未完成或不存在"}, status_code=404)
    return {"clusters": result}


# ─── 论文检索与下载 ──────────────────────────────────────

def _normalize_title(t: str) -> str:
    """归一化标题用于去重比较"""
    t = t.lower().strip()
    t = re.sub(r'[^a-z0-9\s]', '', t)
    t = re.sub(r'\s+', ' ', t).strip()
    return t


def _is_duplicate(t1: str, t2: str) -> bool:
    """判断两个标题是否指向同一篇论文（模糊匹配）"""
    a = _normalize_title(t1)
    b = _normalize_title(t2)
    if not a or not b:
        return False
    # Exact match after normalization
    if a == b:
        return True
    # One contains the other (handles subtitle differences)
    if len(a) > 20 and len(b) > 20:
        if a in b or b in a:
            return True
    # Jaccard similarity on words
    wa, wb = set(a.split()), set(b.split())
    if not wa or not wb:
        return False
    jaccard = len(wa & wb) / len(wa | wb)
    return jaccard > 0.75


async def _curate_papers(papers: list[dict], topic: dict, session_id: str) -> dict:
    """使用 LLM 对论文进行质量策展：识别经典论文、最新突破、综述、关键学者，并生成摘要"""
    if len(papers) == 0:
        return {"_curation_done": False, "_error": "no_papers"}

    from ..services.llm_service import LLMService

    # 只对前 30 篇进行策展
    top_papers = papers[:30]

    paper_list = []
    for i, p in enumerate(top_papers):
        paper_list.append({
            "index": i,
            "id": p.get("id", ""),
            "title": p.get("title", ""),
            "authors": p.get("authors", [])[:5],
            "year": p.get("year"),
            "abstract": (p.get("abstract", "") or "")[:300],
            "citation_count": p.get("citation_count", 0),
            "match_score": p.get("match_score", 0),
            "data_source": p.get("data_source", ""),
        })

    topic_name = topic.get("name", "")
    topic_keywords = topic.get("keywords", [])

    prompt = f"""你是「{topic_name}」领域的资深研究员。请对以下 {len(paper_list)} 篇检索到的论文进行质量策展。

论文列表：
{json.dumps(paper_list, ensure_ascii=False, indent=2)}

请完成以下任务并严格按 JSON 格式输出：

1. **领域经典论文**（被引次数 Top 5，如果论文不足则标注实际数量）：
   - 每篇说明为什么是该领域的基础性工作（1句话）
2. **最新突破**（近 2 年发表在顶会/顶刊的高质量论文，最多 5 篇）：
   - 每篇说明创新点（1句话）
3. **综述论文**（1-2 篇高质量综述）：
   - 说明综述覆盖的范围
4. **关键学者**（3-5 位最具影响力的学者及其代表作）：
   - 每位学者标注其核心研究方向
5. **对每篇经典+突破论文提供 1-2 句话的核心贡献总结**

输出格式：
```json
{{
  "classics": [{{"paper_index": 0, "reason": "该领域奠基性工作，首次提出...", "core_contribution": "一句话核心发现"}}],
  "recent_breakthroughs": [{{"paper_index": 1, "innovation": "提出新方法...", "core_contribution": "一句话核心发现"}}],
  "review_papers": [{{"paper_index": 2, "coverage": "全面综述了..."}}],
  "key_scholars": [{{"name": "学者名", "affiliation_hint": "从论文作者列表推断", "research_focus": "核心研究方向", "representative_work_index": 0}}],
  "overall_assessment": "对该研究方向当前文献状况的综合评价（1句话）"
}}
```"""

    try:
        llm = LLMService(session_id=session_id)
        response = await llm.generate_full(
            prompt=prompt, stage=1, module="paper_curation",
            system_prompt="你是学术文献策展专家，请严格按 JSON 格式输出分析结果。所有文本使用中文。",
        )

        # 提取 JSON
        if "```json" in response:
            s = response.index("```json") + 7
            e = response.index("```", s)
            response = response[s:e]
        elif "```" in response:
            s = response.index("```") + 3
            e = response.index("```", s)
            response = response[s:e]

        curation = json.loads(response)

        # 将策展结果映射回论文
        for paper in top_papers:
            paper["curation_tags"] = []

        for item in curation.get("classics", []):
            idx = item.get("paper_index", -1)
            if 0 <= idx < len(top_papers):
                top_papers[idx]["curation_tags"].append("classic")
                top_papers[idx]["curation_reason"] = item.get("reason", "")
                top_papers[idx]["core_contribution"] = item.get("core_contribution", "")

        for item in curation.get("recent_breakthroughs", []):
            idx = item.get("paper_index", -1)
            if 0 <= idx < len(top_papers):
                top_papers[idx]["curation_tags"].append("recent_breakthrough")
                top_papers[idx]["curation_reason"] = item.get("innovation", "")
                top_papers[idx]["core_contribution"] = item.get("core_contribution", "")

        for item in curation.get("review_papers", []):
            idx = item.get("paper_index", -1)
            if 0 <= idx < len(top_papers):
                top_papers[idx]["curation_tags"].append("review")
                top_papers[idx]["curation_reason"] = item.get("coverage", "")

        # 将关键学者信息附加到对应代表作
        for scholar in curation.get("key_scholars", []):
            idx = scholar.get("representative_work_index", -1)
            if 0 <= idx < len(top_papers):
                top_papers[idx]["curation_tags"].append("key_scholar_work")
                top_papers[idx]["key_scholar"] = {
                    "name": scholar.get("name", ""),
                    "research_focus": scholar.get("research_focus", ""),
                }

        # 添加整体评估
        for paper in top_papers:
            if "curation_tags" in paper and paper["curation_tags"]:
                paper["curation_tags"] = list(set(paper["curation_tags"]))

        curation["_top_papers"] = top_papers
        curation["_curation_done"] = True

        print(f"[CURATION] LLM 策展完成: classics={len(curation.get('classics',[]))}, breakthroughs={len(curation.get('recent_breakthroughs',[]))}, reviews={len(curation.get('review_papers',[]))}, scholars={len(curation.get('key_scholars',[]))}")
        return curation

    except Exception as e:
        print(f"[CURATION] LLM 策展失败: {e}")
        return {"_curation_done": False, "_error": str(e)[:200]}


async def _expand_keywords(core_keywords: list[str], topic_name: str, session_id: str) -> dict:
    """使用 LLM 扩展每个核心关键词为同义词、缩写、中英文变体、不同表述方式"""
    if not core_keywords:
        return {"_raw": {}, "_all_core_lower": [], "_all_variants_lower": [], "_broad_match_terms": [topic_name] if topic_name else [], "_domain_databases": []}

    from ..services.llm_service import LLMService

    prompt = f"""你是「{topic_name}」领域的专业学术检索专家。请对以下核心关键词进行系统性扩展，用于构建高召回率的布尔检索式。

核心关键词：{json.dumps(core_keywords, ensure_ascii=False)}

对每个核心关键词，生成以下变体（每种 2-5 个）：
1. **英文同义词**：含义相近的英文术语或短语
2. **英文缩写**：常见的缩写形式（如 LLM、NLP、MAS）
3. **中文对应词**：准确的中文翻译
4. **不同表述**：该概念在不同子领域的不同表述方式（如 "large language model" 可表述为 "foundation model"、"pretrained transformer" 等）

要求：
- 变体必须是学术界通用的真实术语，不得编造
- 优先扩展前 3 个核心关键词
- 中文变体保留中文原文，英文变体全部小写

严格按以下 JSON 格式输出：
```json
{{
  "expansions": {{
    "核心关键词1原文": {{
      "synonyms": ["synonym1", "synonym2"],
      "abbreviations": ["abb1", "abb2"],
      "chinese": ["中文对应词1", "中文对应词2"],
      "alternative_phrasings": ["alternative phrasing 1", "alternative phrasing 2"]
    }},
    "核心关键词2原文": {{ ... }}
  }},
  "broad_match_terms": ["5-8个能覆盖该领域整体的关键术语"],
  "domain_databases": ["该领域特有的 1-2 个专业数据库名称（如 PubMed、IEEE Xplore、ACM DL）"]
}}
```"""

    try:
        llm = LLMService(session_id=session_id)
        response = await llm.generate_full(
            prompt=prompt, stage=1, module="keyword_expansion",
            system_prompt="你是学术文献检索专家，精通关键词扩展和布尔检索式构建。只输出 JSON。",
        )
        if "```json" in response:
            s = response.index("```json") + 7
            e = response.index("```", s)
            response = response[s:e]
        elif "```" in response:
            s = response.index("```") + 3
            e = response.index("```", s)
            response = response[s:e]
        data = json.loads(response)
        expansions = data.get("expansions", {})

        # Build flattened keyword lists for filtering
        all_core = set()
        all_variants = set()
        for kw, exp in expansions.items():
            all_core.add(kw.lower())
            for variant_list in exp.values():
                if isinstance(variant_list, list):
                    for v in variant_list:
                        if isinstance(v, str):
                            all_variants.add(v.lower())

        print(f"[KEYWORD_EXPANSION] {len(expansions)} keywords expanded: {len(all_core)} core + {len(all_variants)} variants")
        return {
            "_raw": expansions,
            "_all_core_lower": list(all_core),
            "_all_variants_lower": list(all_variants),
            "_broad_match_terms": data.get("broad_match_terms", []),
            "_domain_databases": data.get("domain_databases", []),
        }
    except Exception as e:
        print(f"[KEYWORD_EXPANSION] LLM expansion failed, using raw keywords: {e}")
        all_lower = [kw.lower() for kw in core_keywords]
        return {
            "_raw": {},
            "_all_core_lower": all_lower,
            "_all_variants_lower": all_lower,
            "_broad_match_terms": [],
            "_domain_databases": [],
        }


def _build_boolean_queries(expanded: dict) -> list[dict]:
    """从扩展关键词构建多组布尔检索式，每组含 query 字符串和期望匹配的核心关键词数量"""
    expansions = expanded.get("_raw", {})
    core_kw_list = list(expansions.keys())  # preserve original order
    broad_terms = expanded.get("_broad_match_terms", [])

    queries: list[dict] = []

    # Helper: get all variants for a keyword (including original)
    def _variants(kw: str) -> list[str]:
        exp = expansions.get(kw, {})
        out = [kw]
        for key in ["synonyms", "abbreviations", "alternative_phrasings"]:
            for v in exp.get(key, []):
                if isinstance(v, str) and v not in out:
                    out.append(v)
        return out

    if len(core_kw_list) >= 3:
        kw0_vars = _variants(core_kw_list[0])
        kw1_vars = _variants(core_kw_list[1])
        kw2_vars = _variants(core_kw_list[2])

        # Query A: 精确短语 —— 所有 3 个核心关键词的首选变体同时出现（加引号提高精度）
        queries.append({
            "query": f'"{kw0_vars[0]}" "{kw1_vars[0]}" "{kw2_vars[0]}"',
            "min_core_match": 3, "label": "精确三词短语"
        })

        # Query B: OR 宽松 —— 每个核心关键词取前 2 个变体做 OR
        kw0_or = " OR ".join(f'"{v}"' if " " in v else v for v in kw0_vars[:2])
        kw1_or = " OR ".join(f'"{v}"' if " " in v else v for v in kw1_vars[:2])
        kw2_or = " OR ".join(f'"{v}"' if " " in v else v for v in kw2_vars[:2])
        queries.append({
            "query": f"({kw0_or}) ({kw1_or}) ({kw2_or})",
            "min_core_match": 2, "label": "三词OR宽松"
        })

        # Query C-F: 两两组合（每对取前 2 变体）
        for i, j in [(0, 1), (0, 2), (1, 2)]:
            vi = _variants(core_kw_list[i])[:2]
            vj = _variants(core_kw_list[j])[:2]
            queries.append({
                "query": f'"{vi[0]}" "{vj[0]}"',
                "min_core_match": 2, "label": f"精确配对 {i+1}+{j+1}"
            })

    elif len(core_kw_list) == 2:
        v0 = _variants(core_kw_list[0])[:3]
        v1 = _variants(core_kw_list[1])[:3]
        queries.append({
            "query": f'"{v0[0]}" "{v1[0]}"',
            "min_core_match": 2, "label": "精确双词"
        })
        q0 = " OR ".join(f'"{v}"' if " " in v else v for v in v0)
        q1 = " OR ".join(f'"{v}"' if " " in v else v for v in v1)
        queries.append({
            "query": f"({q0}) ({q1})",
            "min_core_match": 2, "label": "双词OR宽松"
        })

    else:
        # Single keyword or fallback: use variants if available, otherwise raw keyword
        if core_kw_list:
            v0 = _variants(core_kw_list[0])[:5]
            queries.append({
                "query": " OR ".join(f'"{v}"' if " " in v else v for v in v0),
                "min_core_match": 1, "label": "单关键词全变体"
            })
        else:
            # Ultimate fallback: use broad match terms
            queries.append({
                "query": " ".join(broad_terms[:5]) if broad_terms else "artificial intelligence",
                "min_core_match": 1, "label": "兜底广泛检索"
            })

    # Broad match query using domain-level terms
    if broad_terms:
        broad_q = " ".join(broad_terms[:5])
        queries.append({
            "query": broad_q,
            "min_core_match": 1, "label": "领域广泛匹配"
        })

    print(f"[BOOLEAN_QUERIES] Built {len(queries)} queries: {[q['label'] + ': ' + q['query'][:80] for q in queries]}")

    # De-duplicate queries (same query string → keep the one with higher min_core_match)
    seen = {}
    uniq = []
    for q in queries:
        qn = q["query"].strip().lower()
        if qn in seen:
            seen[qn]["min_core_match"] = max(seen[qn]["min_core_match"], q["min_core_match"])
        else:
            seen[qn] = q
            uniq.append(q)
    return uniq[:6]


def _filter_by_criteria(paper: dict, all_keywords_lower: list[str], core_keywords_lower: list[str]) -> tuple[bool, int, dict]:
    """严格多因素筛选：近5年发表 + 被引≥15次 + 同时包含≥2个核心关键词
    返回 (通过筛选?, 匹配分数, 筛选详情)
    """
    title = (paper.get("title", "") or "").lower()
    abstract = (paper.get("abstract", "") or "").lower()
    year = paper.get("year") or 0
    citations = paper.get("citation_count", 0) or 0
    current_year = 2026

    details = {"passed_year": True, "passed_citations": True, "passed_keywords": True}

    # 筛选 1：近 5 年发表（2021-2026）
    if year > 0 and year < current_year - 5:
        details["passed_year"] = False

    # 筛选 2：被引 ≥ 15 次（如无引用数据则放宽）
    if citations > 0 and citations < 15:
        details["passed_citations"] = False

    # 筛选 3：至少 2 个核心关键词在标题或摘要中出现
    # 对于无摘要论文（如 DBLP），放宽至 ≥1 个核心关键词在标题中
    has_abstract = bool(abstract)
    min_core = 2 if has_abstract else 1
    core_hits = 0
    matched_core = []
    for kw in core_keywords_lower:
        if kw in title or kw in abstract:
            core_hits += 1
            matched_core.append(kw)
        # 对无摘要论文：额外检查所有变体关键词
        if not has_abstract and core_hits < min_core:
            for vkw in all_keywords_lower:
                if vkw != kw and vkw in title:
                    break  # counted via all_keywords below
    details["core_hits"] = core_hits
    details["matched_core"] = matched_core
    details["has_abstract"] = has_abstract
    if core_hits < min_core:
        details["passed_keywords"] = False

    passed = details["passed_year"] and details["passed_citations"] and details["passed_keywords"]

    # 计算匹配分数（即使不通过筛选也计算，用于排序和安全阀）
    all_hits = 0
    title_hits = 0
    for kw in all_keywords_lower:
        if kw in title:
            title_hits += 1
            all_hits += 1
        elif kw in abstract:
            all_hits += 1

    score = min(50, core_hits * 15)  # 核心关键词匹配分（0-50）
    score += min(30, all_hits * 3)   # 全部关键词匹配分（0-30）
    cite_bonus = min(10, int(((citations or 0) + 1) ** 0.5))  # 引文加分
    year_bonus = 5 if year and year >= 2024 else (3 if year and year >= 2022 else 0)  # 新近度加分
    source_bonus = min(5, (paper.get("_source_count", 1) - 1) * 2)  # 跨源共识加分

    score += cite_bonus + year_bonus + source_bonus
    return passed, min(100, max(0, score)), details





async def _trace_and_expand(top_papers: list[dict], all_kw_lower: list[str], core_kw_lower: list[str],
                           session_id: str, max_to_trace: int = 10) -> list[dict]:
    """对高分论文进行参考文献追溯 + 施引文献扩展，返回通过筛选的新论文"""
    traced_papers: list[dict] = []
    traced_titles: set[str] = set()

    # 只追溯前 N 篇有 S2 corpusId 的论文
    to_trace = [p for p in top_papers[:max_to_trace] if p.get("s2_corpus_id")]
    if not to_trace:
        # 尝试通过标题在 S2 上查找
        await ws_manager.broadcast(session_id, create_event(
            "progress", 1, "trace",
            f"[追溯] 在 Semantic Scholar 上按标题查找 {min(max_to_trace, len(top_papers))} 篇高分论文...",
            {}
        ))
        for p in top_papers[:max_to_trace]:
            s2 = await find_paper_on_semantic_scholar(p["title"])
            if s2 and s2.get("corpus_id"):
                p["s2_corpus_id"] = s2["corpus_id"]
                to_trace.append(p)

    await ws_manager.broadcast(session_id, create_event(
        "progress", 1, "trace",
        f"[追溯] 对 {len(to_trace)} 篇高分论文进行参考文献追溯 + 施引文献扩展",
        {"papers_with_corpus_id": len(to_trace)}
    ))

    for i, paper in enumerate(to_trace):
        cid = paper.get("s2_corpus_id", "")
        if not cid:
            continue
        await ws_manager.broadcast(session_id, create_event(
            "progress", 1, "trace",
            f"[追溯] ({i+1}/{len(to_trace)}) {paper['title'][:60]}...",
            {"index": i + 1, "total": len(to_trace)}
        ))
        # 并行获取参考文献和施引文献
        refs, cites = await asyncio.gather(
            get_paper_references(cid, limit=25),
            get_paper_citations(cid, limit=25),
        )
        # 筛选：必须通过严格标准
        for p in refs + cites:
            passed, score, details = _filter_by_criteria(p, all_kw_lower, core_kw_lower)
            if passed and p["title"].lower().strip() not in traced_titles:
                p["match_score"] = score
                traced_titles.add(p["title"].lower().strip())
                traced_papers.append(p)

    print(f"[TRACE] References + citations yielded {len(traced_papers)} new papers passing criteria")
    return traced_papers


def _compute_match_for_uploaded(paper: dict, all_kw_lower: list[str], topic_name: str) -> int:
    """为已上传论文计算与选定主题的匹配分数"""
    title = (paper.get("title", "") or "").lower()
    abstract = (paper.get("abstract", "") or "").lower()
    paper_kws = [kw.lower() for kw in paper.get("keywords", [])]

    hits = 0
    title_hits = 0
    for kw in all_kw_lower:
        if kw in title:
            title_hits += 1
            hits += 1
        elif kw in abstract:
            hits += 1
        elif any(kw in pk for pk in paper_kws):
            hits += 0.5

    name_bonus = 0
    topic_lower = topic_name.lower()
    if topic_lower and topic_lower in title:
        name_bonus = 15
    elif topic_lower and topic_lower in abstract:
        name_bonus = 8

    score = min(50, int(hits * 8))
    score += name_bonus
    score += min(10, int(((paper.get("citation_count", 0) or 0) + 1) ** 0.5))
    return min(100, max(0, score))


async def _refine_keywords_batch(papers: list[dict], topic_name: str, session_id: str) -> None:
    """使用 LLM 批量优化下载论文的关键词提取（仅处理关键词质量差的论文）"""
    # 筛选需要优化的论文：关键词少于 5 个或全是自动提取的
    candidates = []
    for i, p in enumerate(papers):
        kws = p.get("keywords", [])
        if len(kws) < 5 or all(len(kw) > 15 for kw in kws):
            candidates.append((i, p))

    if not candidates:
        return

    # 批量处理，每次最多 8 篇
    batch_size = 8
    for batch_start in range(0, len(candidates), batch_size):
        batch = candidates[batch_start:batch_start + batch_size]
        paper_list = []
        for idx, p in batch:
            paper_list.append({
                "index": idx,
                "title": p.get("title", ""),
                "abstract": (p.get("abstract", "") or "")[:400],
                "current_keywords": p.get("keywords", []),
            })

        prompt = f"""你是「{topic_name}」领域的学术专家。请为以下论文精确提取学术关键词。

论文列表：
{json.dumps(paper_list, ensure_ascii=False, indent=2)}

要求：
- 每篇论文提取 5-8 个学术关键词（优先使用标准术语，如 "multi-agent systems" 而非 "multi agent systems"）
- 关键词应包含：核心技术/方法名、关键概念、应用领域
- 优先提取多词短语（如 "reinforcement learning"、"knowledge graph"），而非单个单词
- 关键词全部使用小写英文

严格按以下 JSON 格式输出：
```json
{{
  "keywords_by_paper": [
    {{"paper_index": 0, "keywords": ["keyword1", "keyword2", ...]}},
    {{"paper_index": 1, "keywords": ["keyword1", "keyword2", ...]}}
  ]
}}
```"""

        try:
            from ..services.llm_service import LLMService
            llm = LLMService(session_id=session_id)
            response = await llm.generate_full(
                prompt=prompt, stage=1, module="keyword_refinement",
                system_prompt="你是学术关键词提取专家，严格按 JSON 格式输出。",
            )
            if "```json" in response:
                s = response.index("```json") + 7
                e = response.index("```", s)
                response = response[s:e]
            elif "```" in response:
                s = response.index("```") + 3
                e = response.index("```", s)
                response = response[s:e]

            data = json.loads(response)
            for item in data.get("keywords_by_paper", []):
                idx = item.get("paper_index", -1)
                refined = item.get("keywords", [])
                if 0 <= idx < len(papers) and refined:
                    papers[idx]["keywords"] = refined
                    print(f"[KEYWORD_REFINE] 论文 #{idx}: {len(papers[idx].get('keywords',[]))} → {len(refined)} keywords")
        except Exception as e:
            print(f"[KEYWORD_REFINE] LLM 批量关键词优化失败: {e}")
            continue


@router.post("/{session_id}/search")
async def trigger_search(session_id: str, request: dict):
    """选择主题后触发论文检索与自动下载（新策略：关键词扩展 + 布尔检索 + 追溯扩展）"""
    session = await get_session(session_id)
    if not session:
        return JSONResponse({"error": "会话不存在"}, status_code=404)

    topic = request.get("topic", {})
    max_results = request.get("max_results", 20)
    topic_name = topic.get("name", "")
    topic_keywords = topic.get("keywords", [])

    async def _search_and_download():
        # ── 阶段 A：关键词扩展 ──
        await ws_manager.broadcast(session_id, create_event(
            "progress", 1, "keyword_expansion",
            f"[关键词扩展] LLM 正在扩展 {len(topic_keywords)} 个核心关键词...",
            {"core_keywords": topic_keywords}
        ))
        expanded = await _expand_keywords(topic_keywords, topic_name, session_id)
        all_kw_lower = list(set(
            expanded.get("_all_core_lower", []) + expanded.get("_all_variants_lower", [])
        ))
        core_kw_lower = expanded.get("_all_core_lower", [])

        if not all_kw_lower:
            all_kw_lower = [kw.lower() for kw in topic_keywords]
            core_kw_lower = all_kw_lower

        domain_dbs = expanded.get("_domain_databases", [])
        print(f"[SEARCH] 关键词扩展完成: {len(all_kw_lower)} total keywords (core={len(core_kw_lower)}, variants={len(all_kw_lower)-len(core_kw_lower)})")
        if domain_dbs:
            print(f"[SEARCH] 推荐领域数据库: {domain_dbs}")

        # ── 阶段 B：构建布尔检索式 ──
        boolean_queries = _build_boolean_queries(expanded)
        await ws_manager.broadcast(session_id, create_event(
            "progress", 1, "search",
            f"[布尔检索] 构建 {len(boolean_queries)} 组检索式 × 5 个数据源",
            {"queries": [q["query"][:100] for q in boolean_queries],
             "sources": ["arXiv", "Semantic Scholar", "OpenAlex", "CrossRef", "DBLP"]}
        ))

        # ── 阶段 C：初步检索（所有查询 × 所有 API 并行） ──
        all_raw_papers: list[dict] = []
        for qi, bq in enumerate(boolean_queries):
            per_source = max(8, max_results // len(boolean_queries))
            await ws_manager.broadcast(session_id, create_event(
                "progress", 1, "search",
                f"[检索] 查询 {qi+1}/{len(boolean_queries)} ({bq.get('label','')}): \"{bq['query'][:80]}\"",
                {"query_index": qi + 1, "label": bq.get("label", ""), "per_source": per_source}
            ))
            a, s, o, c, d = await asyncio.gather(
                search_arxiv(bq["query"], max_results=per_source),
                search_semantic_scholar(bq["query"], max_results=per_source),
                search_openalex(bq["query"], max_results=per_source),
                search_crossref(bq["query"], max_results=per_source),
                search_dblp(bq["query"], max_results=per_source),
            )
            batch = a + s + o + c + d
            # 轻量预筛选：至少 1 个核心关键词匹配才保留
            kept = 0
            for p in batch:
                title = (p.get("title", "") or "").lower()
                abstract = (p.get("abstract", "") or "").lower()
                if any(kw in title or kw in abstract for kw in all_kw_lower):
                    p["_query_min_core"] = bq.get("min_core_match", 1)
                    all_raw_papers.append(p)
                    kept += 1
            print(f"[SEARCH] Q{qi+1} ({bq.get('label','')}): raw={len(batch)}, pre-filtered={kept}")

        print(f"[SEARCH] 初步检索总计 {len(all_raw_papers)} 篇（预筛选后）")

        # ── 阶段 D：Fallback ──
        if len(all_raw_papers) == 0:
            await ws_manager.broadcast(session_id, create_event(
                "decision", 1, "search",
                "[检索] 未取得相关论文，请调整关键词或上传文献",
                {"reason": "no_relevant_results", "fallback": False}
            ))

        # ── 阶段 E：去重合并 ──
        merged: list[dict] = []
        for p in all_raw_papers:
            dup_idx = None
            for i, existing in enumerate(merged):
                if _is_duplicate(p["title"], existing["title"]):
                    dup_idx = i
                    break
            if dup_idx is not None:
                existing = merged[dup_idx]
                if not existing.get("abstract") and p.get("abstract"):
                    existing["abstract"] = p["abstract"]
                if not existing.get("pdf_url") and p.get("pdf_url"):
                    existing["pdf_url"] = p["pdf_url"]
                if not existing.get("year") and p.get("year"):
                    existing["year"] = p["year"]
                if not existing.get("s2_corpus_id") and p.get("s2_corpus_id"):
                    existing["s2_corpus_id"] = p["s2_corpus_id"]
                existing["_source_count"] = existing.get("_source_count", 1) + 1
            else:
                p["_source_count"] = 1
                merged.append(p)
        print(f"[SEARCH] 去重: {len(all_raw_papers)} → {len(merged)} 篇")

        # ── 阶段 F：严格多因素筛选 ──
        passed_papers = []
        failed_year = failed_cite = failed_kw = 0
        for paper in merged:
            passed, score, details = _filter_by_criteria(paper, all_kw_lower, core_kw_lower)
            paper["match_score"] = score
            if passed:
                passed_papers.append(paper)
            else:
                if not details["passed_year"]: failed_year += 1
                if not details["passed_citations"]: failed_cite += 1
                if not details["passed_keywords"]: failed_kw += 1

        print(f"[SEARCH] 严格筛选: {len(passed_papers)} 通过 / {len(merged)-len(passed_papers)} 淘汰 "
              f"(年份:{failed_year} 引文:{failed_cite} 关键词:{failed_kw})")

        await ws_manager.broadcast(session_id, create_event(
            "decision", 1, "search",
            f"[筛选] 严格标准（近5年 + 被引≥15 + ≥2核心关键词）：{len(passed_papers)} 篇通过（{failed_year+failed_cite+failed_kw} 篇淘汰）",
            {"passed": len(passed_papers), "failed_year": failed_year,
             "failed_citations": failed_cite, "failed_keywords": failed_kw}
        ))

        # 安全阀：严格筛选后太少 → 放宽关键词要求（仅需 ≥1 核心关键词）
        if len(passed_papers) < 5:
            relaxed = []
            for paper in merged:
                title = (paper.get("title", "") or "").lower()
                abstract = (paper.get("abstract", "") or "").lower()
                if any(kw in title or kw in abstract for kw in core_kw_lower):
                    if paper not in passed_papers:
                        paper["match_score"] = max(10, paper.get("match_score", 0) - 10)
                        relaxed.append(paper)
            passed_papers += relaxed
            await ws_manager.broadcast(session_id, create_event(
                "decision", 1, "search",
                f"[筛选] 严格筛选仅 {len(passed_papers) - len(relaxed)} 篇，放宽至 ≥1 核心关键词 → {len(passed_papers)} 篇",
                {"relaxed_added": len(relaxed)}
            ))

        # 最终安全阀：仍太少 → 取匹配分数最高的前 N 篇
        if len(passed_papers) < 5:
            merged.sort(key=lambda p: p.get("match_score", 0), reverse=True)
            for p in merged:
                if p not in passed_papers:
                    passed_papers.append(p)
                if len(passed_papers) >= 10:
                    break
            await ws_manager.broadcast(session_id, create_event(
                "decision", 1, "search",
                f"[筛选] 最终安全阀生效，保留前 {len(passed_papers)} 篇",
                {}
            ))

        passed_papers.sort(key=lambda p: p.get("match_score", 0), reverse=True)

        # ── 阶段 G：参考文献追溯 + 施引文献扩展 ──
        traced = await _trace_and_expand(passed_papers, all_kw_lower, core_kw_lower, session_id, max_to_trace=8)

        # 将追溯到的论文加入（去重）
        existing_titles = {p["title"].lower().strip() for p in passed_papers}
        for tp in traced:
            if tp["title"].lower().strip() not in existing_titles:
                passed_papers.append(tp)
                existing_titles.add(tp["title"].lower().strip())

        passed_papers.sort(key=lambda p: p.get("match_score", 0), reverse=True)

        # Clean up internal fields
        for p in passed_papers:
            p.pop("_source_count", None)
            p.pop("_query_min_core", None)

        merged = passed_papers[:max_results + 10]

        print(f"[SEARCH] 最终: {len(merged)} 篇论文（含追溯扩展 {len(traced)} 篇）")

        # ── 阶段 H：加载已上传论文 + 计算匹配度 + 统一编号 ──
        s = await get_session(session_id)
        st = s.get("state", {})
        uploaded = st.get("uploaded_papers", [])

        # 为已上传论文计算匹配分数
        for p in uploaded:
            p["match_score"] = _compute_match_for_uploaded(p, all_kw_lower, topic_name)

        # 优化下载论文的关键词（使用 LLM 批量提取）
        await _refine_keywords_batch(merged, topic_name, session_id)

        # 统一编号（上传论文在前，下载论文在后）
        all_papers_unified = []
        for i, p in enumerate(uploaded):
            p["display_index"] = i + 1
            all_papers_unified.append(p)
        offset = len(uploaded)
        for i, p in enumerate(merged):
            p["display_index"] = offset + i + 1
            all_papers_unified.append(p)

        uploaded_count = len(uploaded)
        total_count = len(all_papers_unified)
        print(f"[SEARCH] 统一论文列表: {uploaded_count} 篇上传 + {total_count - uploaded_count} 篇下载 = {total_count} 篇（均已编号）")

        # ── 阶段 I：AI 策展（覆盖全部论文） ──
        try:
            curation = await _curate_papers(all_papers_unified, topic, session_id)
            if curation.get("_curation_done"):
                curation_payload = {
                    "classics": curation.get("classics", []),
                    "recent_breakthroughs": curation.get("recent_breakthroughs", []),
                    "review_papers": curation.get("review_papers", []),
                    "key_scholars": curation.get("key_scholars", []),
                    "overall_assessment": curation.get("overall_assessment", ""),
                    "total_papers": total_count,
                }
                await ws_manager.broadcast(session_id, create_event(
                    "paper_curation", 1, "paper_curation",
                    f"[策展] AI 质量评估完成（覆盖全部 {total_count} 篇论文）：经典 {len(curation.get('classics',[]))} 篇 / 突破 {len(curation.get('recent_breakthroughs',[]))} 篇 / 综述 {len(curation.get('review_papers',[]))} 篇 / 学者 {len(curation.get('key_scholars',[]))} 位",
                    curation_payload
                ))
        except Exception as e:
            print(f"[SEARCH] LLM 策展跳过: {e}")

        # ── 阶段 J：推送统一论文列表（含 PDF 链接，不自动下载） ──
        papers_for_frontend = []
        for p in all_papers_unified:
            clean = {k: v for k, v in p.items() if k not in ("_source_count", "_query_min_core")}
            papers_for_frontend.append(clean)

        await ws_manager.broadcast(session_id, create_event(
            "paper_list", 1, "search",
            f"[检索完成] 共 {len(papers_for_frontend)} 篇论文（{uploaded_count} 上传 + {total_count - uploaded_count} 检索），点击可下载 PDF",
            {"papers": papers_for_frontend, "total": len(papers_for_frontend),
             "uploaded_count": uploaded_count, "downloaded_count": total_count - uploaded_count}
        ))

        # ── 阶段 K：持久化 ──
        st["downloaded_papers"] = merged  # 仅下载论文元数据（无 PDF）
        st["selected_topic"] = topic
        st["all_papers_unified"] = all_papers_unified
        await update_session(session_id, state=st)

        source_counts = {}
        for p in merged:
            src = p.get("data_source", "unknown")
            source_counts[src] = source_counts.get(src, 0) + 1

        await ws_manager.broadcast(session_id, create_event(
            "text", 1, "search",
            f"[检索完成] 共 {total_count} 篇 | 上传 {uploaded_count} 篇 + 检索 {total_count - uploaded_count} 篇 | 来源: {json.dumps(source_counts, ensure_ascii=False)}",
            {"total": total_count, "uploaded": uploaded_count,
             "downloaded": total_count - uploaded_count, "source_counts": source_counts}
        ))

        return all_papers_unified

    job_id = await job_manager.create_job(_search_and_download)

    return {"job_id": job_id, "status": "pending"}


@router.get("/{session_id}/search/{job_id}/status")
async def get_search_status(session_id: str, job_id: str):
    return job_manager.get_status(job_id)


@router.get("/{session_id}/search/{job_id}/result")
async def get_search_result(session_id: str, job_id: str):
    result = job_manager.get_result(job_id)
    if result is None:
        return JSONResponse({"error": "任务未完成或不存在"}, status_code=404)
    return {"papers": result, "total": len(result)}


# ─── 按需下载论文 PDF ────────────────────────────────────

@router.post("/{session_id}/download-paper")
async def download_single_paper(session_id: str, request: dict):
    """用户选择下载单篇论文 PDF（按需下载，非自动）"""
    pdf_url = request.get("pdf_url", "")
    paper_title = request.get("title", "unknown")

    if not pdf_url:
        return JSONResponse({"error": "该论文无可下载 PDF 链接（请通过源链接访问出版商页面手动下载）"}, status_code=400)

    # Reject DOI/abstract page links that aren't direct PDFs
    if re.search(r'doi\.org/', pdf_url) and not pdf_url.endswith('.pdf'):
        return JSONResponse({
            "error": f"该链接为 DOI 页面而非直接 PDF 链接，请通过源链接访问后手动下载。DOI: {pdf_url}",
            "ok": False,
        }, status_code=200)

    download_dir = Path(UPLOAD_DIR) / session_id / "downloaded_papers"
    download_dir.mkdir(parents=True, exist_ok=True)

    local_path = await download_paper_pdf(pdf_url, str(download_dir), session_id)

    if local_path:
        await ws_manager.broadcast(session_id, create_event(
            "progress", 1, "download",
            f"[下载] ✓ {paper_title[:60]} 下载完成",
            {"paper_title": paper_title, "pdf_path": local_path, "ok": True}
        ))
        return {"pdf_path": local_path, "ok": True}
    else:
        return JSONResponse({
            "error": f"PDF 下载失败，请尝试通过原始链接手动下载: {pdf_url}",
            "pdf_url": pdf_url,
            "ok": False,
        }, status_code=200)


# ─── 论文选择 ────────────────────────────────────────────

@router.post("/{session_id}/select-papers")
async def select_final_papers(session_id: str, request: dict):
    """用户选择最终用于后续阶段的论文"""
    session = await get_session(session_id)
    if not session:
        return JSONResponse({"error": "会话不存在"}, status_code=404)

    selected_ids = set(request.get("paper_ids", []))

    state = session.get("state", {})
    all_papers = state.get("uploaded_papers", []) + state.get("downloaded_papers", [])

    final_papers = [p for p in all_papers if p["id"] in selected_ids and p.get("data_source") != "fallback"]
    if not final_papers or {p["id"] for p in final_papers} != selected_ids:
        return JSONResponse({"error": "请重新选择有效的论文"}, status_code=400)
    for paper in all_papers:
        paper["selected"] = paper["id"] in selected_ids
    changed = selected_ids != {p["id"] for p in state.get("final_papers", [])}
    if changed:
        clear_downstream_state(state, 2)
    state["final_papers"] = final_papers
    status = {} if changed else session["stage_status"]
    status["1"] = "completed"
    await update_session(session_id, state=state, stage_status=status, current_stage=2)

    await ws_manager.broadcast(session_id, create_event(
        "stage_change", 1, "selection",
        f"阶段一完成：已选择 {len(final_papers)} 篇论文",
        {"final_count": len(final_papers)}
    ))

    return {"final_papers": final_papers, "count": len(final_papers), "changed": changed}


@router.get("/{session_id}/download-folder")
async def get_download_folder_info(session_id: str):
    """获取论文存储文件夹路径"""
    session = await get_session(session_id)
    if not session:
        return JSONResponse({"error": "会话不存在"}, status_code=404)
    session_folder = SESSIONS_DIR / session_id
    session_folder.mkdir(parents=True, exist_ok=True)
    ul_folder = session_folder / "uploaded_papers"
    ul_folder.mkdir(parents=True, exist_ok=True)
    dl_folder = session_folder / "downloaded_papers"
    dl_folder.mkdir(parents=True, exist_ok=True)
    ul_count = len(list(ul_folder.glob("*.pdf")))
    dl_count = len(list(dl_folder.glob("*.pdf")))
    return {
        "path": str(session_folder.resolve()),
        "pdf_count": ul_count + dl_count,
        "uploaded_count": ul_count,
        "downloaded_count": dl_count,
    }


@router.post("/{session_id}/open-download-folder")
async def open_download_folder(session_id: str, request: dict = {}):
    """在文件资源管理器中打开论文存储文件夹（可指定子文件夹）"""
    session = await get_session(session_id)
    if not session:
        return JSONResponse({"error": "会话不存在"}, status_code=404)
    subfolder = request.get("subfolder", "")
    session_folder = SESSIONS_DIR / session_id
    if subfolder and subfolder in ("uploaded_papers", "downloaded_papers"):
        target = session_folder / subfolder
    else:
        target = session_folder
    target.mkdir(parents=True, exist_ok=True)
    try:
        os.startfile(str(target.resolve()))
        return {"ok": True, "path": str(target.resolve())}
    except Exception as e:
        return JSONResponse({"error": str(e), "ok": False}, status_code=500)
