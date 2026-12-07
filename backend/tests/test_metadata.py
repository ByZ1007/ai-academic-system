"""Tests for metadata extraction budgets, validation and incremental persistence."""

import copy
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from backend.services.paper_service import correct_paper_metadata, extract_full_text
from backend.routers import stage1_search


class MetadataTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.paper = {"id": "paper1", "title": "Original", "authors": ["Original author"],
                      "abstract": "Original abstract", "keywords": ["original"], "year": 2024,
                      "pdf_path": "example.pdf"}
        self.llm = SimpleNamespace(generate_full=AsyncMock(), client=SimpleNamespace(close=AsyncMock()))

    async def correct(self, response):
        self.llm.generate_full.return_value = response
        with patch('backend.services.paper_service.extract_full_text', return_value='x' * 6000), \
             patch('backend.services.llm_service.LLMService', return_value=self.llm):
            return await correct_paper_metadata(self.paper)

    async def test_limits_input_output_and_preserves_unknown_fields(self):
        result = await self.correct(json.dumps({"title": "Corrected", "authors": [],
            "abstract": "", "keywords": ["new"], "year": None}))
        self.assertTrue(result["metadata_verified"])
        self.assertEqual(result["authors"], self.paper["authors"])
        self.assertEqual(result["abstract"], self.paper["abstract"])
        self.assertEqual(result["year"], self.paper["year"])
        request = self.llm.generate_full.call_args.kwargs
        self.assertEqual(len(request['prompt']), 3200)
        self.assertEqual(request['max_output_tokens'], 900)
        self.assertEqual(request['max_attempts'], 1)
        self.assertEqual(request['request_timeout'], 45)
        self.assertFalse(request['use_output_constraints'])
        self.llm.client.close.assert_awaited_once()
        self.assertNotIn('metadata_verified', self.paper)

    async def test_invalid_field_does_not_partially_overwrite_paper(self):
        result = await self.correct(json.dumps({"title": "Changed", "authors": "not an array",
            "abstract": "", "keywords": [], "year": None}))
        self.assertEqual(result['title'], self.paper['title'])
        self.assertFalse(result['metadata_verified'])
        self.assertIn('JSON', result['metadata_error'])

    async def test_verified_paper_does_not_use_model(self):
        self.paper['metadata_verified'] = True
        with patch('backend.services.paper_service.extract_full_text') as extract:
            result = await correct_paper_metadata(self.paper)
        extract.assert_not_called()
        self.assertTrue(result['metadata_verified'])

    async def test_empty_pdf_retains_original_and_shows_reason(self):
        with patch('backend.services.paper_service.extract_full_text', return_value=''):
            result = await correct_paper_metadata(self.paper)
        self.assertEqual(result['title'], self.paper['title'])
        self.assertFalse(result['metadata_verified'])
        self.assertIn('OCR', result['metadata_error'])

    def test_pdf_reading_stops_at_budget(self):
        pages = [MagicMock(), MagicMock(), MagicMock()]
        pages[0].extract_text.return_value = 'x' * 4000
        with patch('backend.services.paper_service.PdfReader', return_value=SimpleNamespace(pages=pages)):
            self.assertEqual(len(extract_full_text('example.pdf')), 3200)
        pages[1].extract_text.assert_not_called()
        pages[2].extract_text.assert_not_called()

    async def test_batch_skips_verified_and_saves_each_result(self):
        papers = [dict(self.paper, id='verified', metadata_verified=True),
                  dict(self.paper, id='first'), dict(self.paper, id='second')]
        state = {'uploaded_papers': papers}
        saved = []
        factories = []
        async def create(factory):
            factories.append(factory)
            return 'testjob'
        async def save(session_id, **kwargs):
            state.update(copy.deepcopy(kwargs['state']))
            saved.append(copy.deepcopy(state))
        async def correct(paper, session_id):
            if paper['id'] == 'second':
                self.assertTrue(state['uploaded_papers'][1]['metadata_verified'])
                return dict(paper, metadata_verified=False, metadata_error='timeout')
            return dict(paper, metadata_verified=True)
        with patch.object(stage1_search, 'get_session', AsyncMock(side_effect=lambda _: {'state': copy.deepcopy(state)})), \
             patch.object(stage1_search, 'update_session', side_effect=save), \
             patch.object(stage1_search.job_manager, 'create_job', side_effect=create), \
             patch.object(stage1_search.job_manager, 'update_progress'), \
             patch.object(stage1_search.ws_manager, 'broadcast', AsyncMock()), \
             patch.object(stage1_search, 'correct_paper_metadata', side_effect=correct) as call:
            response = await stage1_search.verify_metadata('session', {})
            results = await factories[0]()
        self.assertEqual(response['total'], 2)
        self.assertEqual(call.call_count, 2)
        self.assertEqual(len(saved), 2)
        self.assertEqual(len(state['uploaded_papers']), 3)
        self.assertFalse(results[1]['metadata_verified'])
