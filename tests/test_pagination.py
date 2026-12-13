import unittest

from playwright.sync_api import sync_playwright
from unittest.mock import patch

import config
import workua


class PaginationTests(unittest.TestCase):
    def test_empty_city_results_do_not_collect_other_city_recommendations(self):
        with patch.object(config, "REQUEST_DELAY", (0, 0)), sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page()
            page.route("**/*", lambda route: route.fulfill(
                content_type="text/html; charset=utf-8", body=(
                    '<input id="search" value="python"><input id="city-id" value="446">'
                    '<input id="city" value="Кременчук">'
                    '<b class="ga-search-no-results">За вашим запитом вакансій поки немає.</b>'
                    '<div id="pjax-jobs-list"><h2><a href="/jobs/999/">Suggestion</a></h2></div>'
                )
            ))
            try:
                self.assertEqual(workua.get_all_vacancy_links(page, "python", "Кременчук"), [])
            finally:
                browser.close()

    def test_remote_location_is_verified_and_cannot_fall_back_to_all_ukraine(self):
        with patch.object(config, "REQUEST_DELAY", (0, 0)), sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page()
            urls = []

            def remote_page(route):
                urls.append(route.request.url)
                route.fulfill(content_type="text/html; charset=utf-8", body=(
                    '<input id="search" value="python"><input id="city-id" value="60">'
                    '<input id="city" value="Дистанційно"><div id="pjax-jobs-list">'
                    '<h2><a href="/jobs/123/">Job</a></h2></div>'
                ))

            page.route("**/*", remote_page)
            try:
                self.assertEqual(workua.get_all_vacancy_links(page, "python", "Дистанційно"),
                                 ["https://www.work.ua/jobs/123/"])
                self.assertEqual(urls, ["https://www.work.ua/jobs-remote-python/"])
                with self.assertRaisesRegex(RuntimeError, "region unexpectedly changed"):
                    workua.get_all_vacancy_links(page, "python", "Київ")
            finally:
                browser.close()

    def test_real_browser_pagination_and_url_deduplication(self):
        # The DOM structure and next-link text were inspected on the real search page.
        with patch.object(config, "REQUEST_DELAY", (0, 0)), sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page()
            visited = []

            def search_page(route):
                url = route.request.url
                visited.append(url)
                ids = ["111", "222"] if "page=2" not in url else ["222", "333"]
                next_page = '<a href="/jobs-python/?page=2"><span>Наступна</span><span></span></a>'
                if "page=2" in url:
                    next_page = ""
                cards = "".join(f'<h2><a href="/jobs/{job_id}/?source=search">Job</a></h2>' for job_id in ids)
                route.fulfill(content_type="text/html; charset=utf-8", body=(
                    '<input id="search" value="python"><input id="city-id" value="0">'
                    '<input id="city" value="Вся Україна">'
                    f'<div id="pjax-jobs-list">{cards}</div>{next_page}'
                ))

            page.route("**/*", search_page)
            try:
                urls = workua.get_all_vacancy_links(page, "python")
                self.assertEqual(urls, [f"https://www.work.ua/jobs/{i}/" for i in ("111", "222", "333")])
                self.assertEqual(len(visited), 2)
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
