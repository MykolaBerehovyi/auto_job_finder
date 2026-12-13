import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import config
import database
import main
import workua


class BotTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(config, "DB_PATH", Path(self.directory.name) / "test.db")
        self.db_patch.start()
        database.init_db()
        self.vacancy = {
            "url": "https://www.work.ua/jobs/123/",
            "workua_id": "123", "title": "Python developer",
            "company": "Example", "description": "Test", "search_query": "python",
        }

    def tearDown(self):
        self.db_patch.stop()
        self.directory.cleanup()

    def test_database_idempotency_and_persistence(self):
        database.save_vacancy(self.vacancy)
        database.save_vacancy(self.vacancy)
        self.assertTrue(database.vacancy_exists(self.vacancy["url"]))
        self.assertEqual(database.get_vacancy(self.vacancy["url"])["applied"], 0)
        database.mark_as_applied(self.vacancy["url"])
        database.init_db()
        saved = database.get_vacancy(self.vacancy["url"])
        self.assertEqual(saved["applied"], 1)
        self.assertIsNotNone(saved["applied_at"])
        with database.connect() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM vacancies").fetchone()[0], 1)

    def test_url_normalization(self):
        self.assertEqual(workua.canonical_vacancy_url("/jobs/123/?source=search#x"), self.vacancy["url"])
        self.assertEqual(workua.canonical_vacancy_url("https://work.ua/en/jobs/123/"), self.vacancy["url"])
        self.assertIsNone(workua.canonical_vacancy_url("https://other.example/jobs/123/"))
        self.assertIsNone(workua.canonical_vacancy_url("/jobs-python/"))

    def run_bot(self, success=True, **options):
        with (
            patch.object(workua, "get_all_vacancy_links", return_value=[self.vacancy["url"]]),
            patch.object(workua, "parse_vacancy", return_value=self.vacancy) as parse,
            patch.object(workua, "already_applied_on_page", return_value=False),
            patch.object(workua, "apply_to_vacancy", return_value=success) as apply,
            patch.object(main.time, "sleep"),
        ):
            result = main.run(object(), **options)
            return result, parse.call_count, apply.call_count

    def test_success_then_restart_never_applies_twice(self):
        result, _, calls = self.run_bot()
        self.assertEqual((result["sent"], calls), (1, 1))
        result, parses, calls = self.run_bot()
        self.assertEqual((result["already_applied"], parses, calls), (1, 0, 0))

    def test_unconfirmed_application_is_never_retried_automatically(self):
        result, _, calls = self.run_bot(success=False)
        self.assertEqual((result["failed"], calls), (1, 1))
        self.assertEqual(database.get_vacancy(self.vacancy["url"])["applied"], 0)
        result, _, calls = self.run_bot(success=True)
        self.assertEqual((result["sent"], result["manual"], calls), (0, 1, 0))
        self.assertEqual(database.get_vacancy(self.vacancy["url"])["applied"], 0)

    def test_dry_run_saves_without_applying(self):
        result, _, calls = self.run_bot(dry_run=True)
        self.assertEqual((result["new"], calls), (1, 0))
        self.assertEqual(database.get_vacancy(self.vacancy["url"])["applied"], 0)

    def test_zero_limit_sends_nothing(self):
        _, parses, calls = self.run_bot(limit=0)
        self.assertEqual((parses, calls), (0, 0))

    def test_exception_does_not_stop_next_query(self):
        with (
            patch.object(workua, "get_all_vacancy_links", side_effect=RuntimeError("search unavailable")),
        ):
            result = main.run(object())
        self.assertEqual(result["sent"], 0)
        self.assertEqual(result["search_failed"], 2)

    def test_vacancy_error_does_not_stop_following_vacancy(self):
        second = {**self.vacancy, "url": "https://www.work.ua/jobs/456/", "workua_id": "456"}
        with (
            patch.object(workua, "get_all_vacancy_links", return_value=[self.vacancy["url"], second["url"]]),
            patch.object(workua, "parse_vacancy", side_effect=[self.vacancy, second]),
            patch.object(workua, "already_applied_on_page", return_value=False),
            patch.object(workua, "apply_to_vacancy", side_effect=[RuntimeError("missing button"), True]),
            patch.object(main.time, "sleep"),
        ):
            result = main.run(object())
        self.assertEqual((result["failed"], result["sent"]), (1, 1))
        self.assertEqual(database.get_vacancy(self.vacancy["url"])["applied"], 0)
        self.assertEqual(database.get_vacancy(second["url"])["applied"], 1)


if __name__ == "__main__":
    unittest.main()
