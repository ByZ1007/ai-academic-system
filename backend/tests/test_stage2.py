import asyncio
import copy
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from backend.job_manager import AsyncJobManager
from backend.services.knowledge_graph import extract_knowledge_graph, parse_graph
from backend.services.review_service import generate_literature_review
from backend.routers import stage2_analysis as routes

PAPERS = [{"id": "p1", "title": "Known paper", "authors": ["Known author"], "abstract": "a" * 1000}]
GRAPH = {"nodes": [{"id": "n1", "label": "Method", "type": "method", "paper_ids": ["p1"]}], "edges": []}


class Stage2ServicesTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.llm = SimpleNamespace(generate_full=AsyncMock(), client=SimpleNamespace(close=AsyncMock()))

    async def test_graph_budget_validation_and_cleanup(self):
        self.llm.generate_full.return_value = json.dumps(GRAPH)
        with patch('backend.services.knowledge_graph.LLMService', return_value=self.llm):
            self.assertEqual(await extract_knowledge_graph(PAPERS), GRAPH)
        request = self.llm.generate_full.call_args.kwargs
        self.assertEqual(len(json.loads(request['prompt'])[0]['abstract']), 500)
        self.assertLess(request['max_output_tokens'], 8192)
        self.assertEqual(request['max_attempts'], 1)
        self.assertTrue(request['raise_on_error'])
        self.assertFalse(request['use_output_constraints'])
        self.llm.client.close.assert_awaited_once()

    def test_invalid_graphs_are_not_silent_success(self):
        bad_ref = copy.deepcopy(GRAPH)
        bad_ref['nodes'][0]['paper_ids'] = ['invented']
        for graph in [{}, {'nodes': [], 'edges': []}, bad_ref,
                      dict(GRAPH, nodes=GRAPH['nodes'] * 2),
                      dict(GRAPH, edges=[{'source': 'n1', 'target': 'missing', 'relation': 'compares', 'label': 'x'}])]:
            with self.subTest(graph=graph), self.assertRaises(ValueError):
                parse_graph(json.dumps(graph), PAPERS)

    async def test_timeout_propagates_and_client_closes(self):
        self.llm.generate_full.side_effect = RuntimeError('模型请求超时')
        with patch('backend.services.knowledge_graph.LLMService', return_value=self.llm):
            with self.assertRaisesRegex(RuntimeError, '超时'):
                await extract_knowledge_graph(PAPERS)
        self.llm.client.close.assert_awaited_once()

    async def test_review_uses_local_references_and_rejects_error_text(self):
        with patch('backend.services.review_service.LLMService', return_value=self.llm):
            self.llm.generate_full.return_value = '## 引言\n' + '基于已提供的摘要 [1]。' * 20
            result = await generate_literature_review(PAPERS, GRAPH)
            self.assertIn('[1] Known author. Known paper.', result)
            self.assertIn('年份未提供', result)
            for bad in ['', '错误：模型请求超时', '无法生成']:
                self.llm.generate_full.return_value = bad
                with self.assertRaises(ValueError):
                    await generate_literature_review(PAPERS, GRAPH)


class Stage2JobTests(unittest.IsolatedAsyncioTestCase):
    async def test_duplicate_job_is_reused_then_retry_gets_new_job(self):
        manager = AsyncJobManager()
        started = asyncio.Event()
        release = asyncio.Event()
        async def work():
            started.set()
            await release.wait()
            return GRAPH
        with patch.object(routes, 'job_manager', manager), patch.object(routes, '_active_jobs', {}):
            first = await routes._start_job('s', 'knowledge_graph', work)
            second = await routes._start_job('s', 'knowledge_graph', work)
            self.assertEqual(first['job_id'], second['job_id'])
            await started.wait()
            release.set()
            for _ in range(20):
                await asyncio.sleep(0)
            self.assertEqual(manager.get_status(first['job_id'])['status'], 'completed')
            third = await routes._start_job('s', 'knowledge_graph', work)
            self.assertNotEqual(first['job_id'], third['job_id'])
            for _ in range(20):
                await asyncio.sleep(0)

    async def test_failure_preserves_old_results_and_emits_error(self):
        session = {'state': {'final_papers': PAPERS, 'knowledge_graph': GRAPH, 'literature_review_content': 'old'},
                   'stage_status': {'2': 'completed'}}
        manager = AsyncJobManager()
        with patch.object(routes, 'job_manager', manager), patch.object(routes, '_active_jobs', {}), \
             patch.object(routes, 'get_session', AsyncMock(return_value=copy.deepcopy(session))), \
             patch.object(routes, 'update_session', AsyncMock()) as save, \
             patch.object(routes.ws_manager, 'broadcast', AsyncMock()) as broadcast, \
             patch.object(routes, 'extract_knowledge_graph', AsyncMock(side_effect=ValueError('invalid JSON'))):
            job = await routes.trigger_knowledge_graph('s')
            for _ in range(20):
                await asyncio.sleep(0)
            self.assertEqual(manager.get_status(job['job_id'])['status'], 'failed')
            self.assertEqual(routes._result(job['job_id']).status_code, 409)
            save.assert_not_awaited()
            self.assertEqual(broadcast.call_args.args[1]['type'], 'error')

    async def test_review_success_saves_file_and_completes_stage(self):
        session = {'state': {'final_papers': PAPERS, 'knowledge_graph': GRAPH}, 'stage_status': {}}
        factories = []
        async def capture(sid, module, factory):
            factories.append(factory)
            return {'job_id': 'j'}
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(routes, 'SESSIONS_DIR', Path(tmp)), \
             patch.object(routes, '_start_job', side_effect=capture), \
             patch.object(routes, 'get_session', AsyncMock(return_value=copy.deepcopy(session))), \
             patch.object(routes, 'update_session', AsyncMock()) as save, \
             patch.object(routes.ws_manager, 'broadcast', AsyncMock()) as broadcast, \
             patch.object(routes, 'generate_literature_review', AsyncMock(return_value='valid review')):
            await routes.trigger_literature_review('s')
            await factories[0]()
            self.assertEqual(save.call_args.kwargs['stage_status']['2'], 'completed')
            self.assertEqual((Path(tmp) / 's/outputs/literature_review.md').read_text(encoding='utf-8'), 'valid review')
            self.assertTrue(broadcast.call_args.args[1]['details']['stage_completed'])
