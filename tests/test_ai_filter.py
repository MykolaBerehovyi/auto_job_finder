import json
import tempfile
import unittest
import io
from contextlib import redirect_stdout
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import ai_filter
import config
import database
import main
import workua


class AIFilterTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        db_patch = patch.object(config, "DB_PATH", Path(directory.name) / "test.db")
        db_patch.start()
        self.addCleanup(db_patch.stop)
        log_patch = patch.object(config, "LOG_DIR", Path(directory.name) / "logs")
        log_patch.start()
        self.addCleanup(log_patch.stop)
        database.init_db()
        self.vacancy = {"url": "https://www.work.ua/jobs/123/", "workua_id": "123",
                        "title": "Python developer", "company": "Example",
                        "description": "Build APIs", "search_query": "python"}
        database.save_vacancy(self.vacancy)

    def decision(self, exclude=False):
        return {self.vacancy["url"]: {"exclude": exclude, "reason": "Test decision"}}

    def test_no_prompt_never_calls_api(self):
        with patch.object(ai_filter, "analyze_batch") as analyze:
            for prompt in (None, "", "  "):
                self.assertEqual(ai_filter.filter_vacancies([self.vacancy], "mode", prompt),
                                 ([self.vacancy], 0, 0))
        analyze.assert_not_called()

    def test_exclusion_keeps_applied_zero(self):
        with patch.object(ai_filter, "analyze_batch", return_value=self.decision(True)):
            result = ai_filter.filter_vacancies([self.vacancy], "civilian", "Exclude military")
        self.assertEqual(result, ([], 1, 0))
        self.assertEqual(database.get_vacancy(self.vacancy["url"])["applied"], 0)

    def test_cache_is_scoped_by_mode_prompt_content_and_model(self):
        with patch.object(ai_filter, "analyze_batch", return_value=self.decision()) as analyze:
            ai_filter.filter_vacancies([self.vacancy], "civilian", "Prompt 1")
            ai_filter.filter_vacancies([self.vacancy], "civilian", "Prompt 1")
            self.assertEqual(analyze.call_count, 1)
            ai_filter.filter_vacancies([self.vacancy], "other", "Prompt 1")
            ai_filter.filter_vacancies([self.vacancy], "civilian", "Prompt 2")
            changed = {**self.vacancy, "description": "Updated description"}
            ai_filter.filter_vacancies([changed], "civilian", "Prompt 2")
            with patch.object(config, "AI_MODEL", "another-model"):
                ai_filter.filter_vacancies([changed], "civilian", "Prompt 2")
            self.assertEqual(analyze.call_count, 5)

    def test_api_failure_does_not_allow_unreviewed_vacancies(self):
        with patch.object(ai_filter, "analyze_batch", side_effect=RuntimeError("offline")):
            self.assertEqual(ai_filter.filter_vacancies([self.vacancy], "civilian", "Prompt"),
                             ([], 0, 1))

    def test_incomplete_duplicate_unknown_and_wrong_type_decisions_are_rejected(self):
        correct = {"exclude": False, "reason": "Allowed"}
        for rows in ({}, [correct, correct], {"unknown": correct},
                     {"v1": {**correct, "exclude": "false"}},
                     {"v1": correct, "v2": correct}):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                ai_filter.validate_decisions({"decisions": rows}, [self.vacancy])

    def test_schema_requires_one_named_decision_per_vacancy(self):
        vacancies = [{**self.vacancy, "url": f"https://www.work.ua/jobs/{i}/"} for i in range(16)]
        request = ai_filter.build_request(vacancies, "Prompt")
        schema = request["text"]["format"]["schema"]["properties"]["decisions"]
        expected = [f"v{i}" for i in range(1, 17)]
        self.assertEqual(list(schema["properties"]), expected)
        self.assertEqual(schema["required"], expected)
        self.assertFalse(schema["additionalProperties"])
        data = json.loads(request["input"][1]["content"])
        self.assertEqual([row["id"] for row in data], expected)
        self.assertNotIn("https://", request["input"][1]["content"])

    def test_reordered_short_ids_map_to_correct_urls(self):
        vacancies = [self.vacancy, {**self.vacancy, "url": "https://www.work.ua/jobs/456/"}]
        decisions = ai_filter.validate_decisions({"decisions": {
            "v2": {"exclude": True, "reason": "Military"},
            "v1": {"exclude": False, "reason": "Civilian"},
        }}, vacancies)
        self.assertFalse(decisions[vacancies[0]["url"]]["exclude"])
        self.assertTrue(decisions[vacancies[1]["url"]]["exclude"])

    def test_duplicate_json_keys_are_rejected_before_overwriting(self):
        with self.assertRaisesRegex(ValueError, "duplicate JSON key: v1"):
            json.loads('{"decisions":{"v1":{},"v1":{}}}',
                       object_pairs_hook=ai_filter.reject_duplicate_keys)

    def test_failed_validation_preserves_response_and_reports_paid_usage(self):
        response = {"id": "response-test", "status": "completed",
                    "usage": {"input_tokens": 123, "output_tokens": 45},
                    "output": [{"content": [{"type": "output_text", "text": json.dumps({
                        "decisions": {"unknown": {"exclude": False, "reason": "test"}}
                    })}]}]}
        with patch.dict("os.environ", {config.AI_KEY_ENV: "test-key"}), \
                patch.object(ai_filter, "urlopen", return_value=BytesIO(json.dumps(response).encode())), \
                redirect_stdout(io.StringIO()) as output, self.assertRaisesRegex(ValueError, "IDs mismatch"):
            ai_filter.analyze_batch([self.vacancy], "Prompt")
        records = list(config.LOG_DIR.glob("ai-*.json"))
        self.assertEqual(len(records), 1)
        data = json.loads(records[0].read_text(encoding="utf-8"))
        self.assertEqual(data["outcome"], "failed")
        self.assertEqual(data["response"]["id"], "response-test")
        self.assertEqual(data["vacancies"]["v1"]["url"], self.vacancy["url"])
        self.assertIn("input=123, output=45", output.getvalue())

    def test_complete_16_vacancy_response_is_accepted_and_logged(self):
        vacancies = [{**self.vacancy, "url": f"https://www.work.ua/jobs/{i}/"} for i in range(16)]
        response = {"status": "completed", "output": [{"content": [{"type": "output_text",
                    "text": json.dumps({"decisions": {f"v{i}": {"exclude": i % 2 == 0, "reason": "test"}
                                                        for i in range(16, 0, -1)}})}]}]}
        with patch.dict("os.environ", {config.AI_KEY_ENV: "test-key"}), \
                patch.object(ai_filter, "urlopen", return_value=BytesIO(json.dumps(response).encode())), \
                redirect_stdout(io.StringIO()):
            decisions = ai_filter.analyze_batch(vacancies, "Prompt")
        self.assertEqual(len(decisions), 16)
        self.assertFalse(decisions[vacancies[0]["url"]]["exclude"])
        self.assertTrue(decisions[vacancies[1]["url"]]["exclude"])
        record = json.loads(next(config.LOG_DIR.glob("ai-*.json")).read_text(encoding="utf-8"))
        self.assertEqual(record["outcome"], "accepted")

    def test_batches_respect_count_and_preserve_full_text(self):
        rows = [{**self.vacancy, "url": str(i)} for i in range(51)]
        with patch.object(config, "AI_BATCH_SIZE", 50):
            self.assertEqual([len(batch) for batch in ai_filter.make_batches(rows)], [50, 1])
        with patch.object(config, "AI_BATCH_MAX_CHARS", 1):
            self.assertEqual([len(batch) for batch in ai_filter.make_batches(rows[:2])], [1, 1])
            self.assertEqual(next(ai_filter.make_batches(rows[:1]))[0]["description"], "Build APIs")

    def test_request_contains_only_public_vacancy_fields(self):
        request = ai_filter.build_request([{**self.vacancy, "private_resume": "SECRET"}], "Prompt")
        self.assertNotIn("SECRET", json.dumps(request))
        self.assertFalse(request["store"])
        self.assertEqual(request["text"]["format"]["type"], "json_schema")

    def test_reasoning_setting_can_be_disabled_for_other_models(self):
        with patch.object(config, "AI_REASONING_EFFORT", ""):
            request = ai_filter.build_request([self.vacancy], "Prompt")
        self.assertNotIn("reasoning", request)

    def test_incomplete_response_and_refusal_fail(self):
        responses = [
            {"status": "incomplete", "output": []},
            {"status": "completed", "output": [{"content": [{"type": "refusal"}]}]},
        ]
        for response in responses:
            with (
                patch.dict("os.environ", {config.AI_KEY_ENV: "test-key"}),
                patch.object(ai_filter, "urlopen", return_value=BytesIO(json.dumps(response).encode())),
                self.assertRaises(RuntimeError),
            ):
                ai_filter.analyze_batch([self.vacancy], "Prompt")

    def test_mode_regions_deduplicate_before_parsing(self):
        mode = {"queries": ["python", "backend"], "cities": config.DEFAULT_CITIES}
        with (
            patch.object(workua, "get_all_vacancy_links", return_value=[self.vacancy["url"]]) as search,
            patch.object(workua, "parse_vacancy", return_value=self.vacancy) as parse,
            patch.object(workua, "apply_to_vacancy") as apply,
        ):
            stats = main.run(object(), mode=mode, dry_run=True)
        self.assertEqual(search.call_count, 8)
        self.assertEqual(parse.call_count, 1)
        self.assertEqual(stats["found"], 1)
        apply.assert_not_called()

    def test_ai_runs_after_collection_and_prevents_excluded_applications(self):
        mode = {"queries": ["python"], "cities": ["Вся Україна"], "ai_prompt": "Prompt"}
        with (
            patch.object(workua, "get_all_vacancy_links", return_value=[self.vacancy["url"]]),
            patch.object(workua, "parse_vacancy", return_value=self.vacancy),
            patch.object(workua, "already_applied_on_page", return_value=False),
            patch.object(ai_filter, "analyze_batch", return_value=self.decision(True)),
            patch.object(workua, "apply_to_vacancy") as apply,
        ):
            stats = main.run(object(), mode=mode, mode_id="civilian")
        self.assertEqual(stats["excluded"], 1)
        apply.assert_not_called()


if __name__ == "__main__":
    unittest.main()
