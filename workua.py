import re
import time
from urllib.parse import parse_qs, quote, urljoin, urlparse

import config
from browser import challenge_visible, manual_action, navigate, wait_for_manual_checks
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from vacancy_rules import hard_exclusion, special_instruction

# These selectors were inspected in an authenticated browser, including one
# real submission and the site's confirmation for that vacancy.
SUCCESS_TEXT = "Доки чекатимете відповідь від цього роботодавця"
ALREADY_APPLIED_TEXT = "Ви вже відгукалися на цю вакансію"


def application_confirmed(page, vacancy):
    """Require the observed Work.ua confirmation page for this exact vacancy."""
    current = urlparse(page.url)
    sent_page = (
        current.hostname == "www.work.ua"
        and current.path == "/jobseeker/my/resumes/sent/"
        and parse_qs(current.query).get("job_id") == [vacancy["workua_id"]]
        and page.get_by_text(SUCCESS_TEXT, exact=False).first.is_visible()
    )
    return sent_page or already_applied_on_page(page, vacancy)


def already_applied_on_page(page, vacancy):
    if canonical_vacancy_url(page.url) != vacancy["url"]:
        return False
    message = page.locator("#already-sent-top")
    return message.is_visible() and ALREADY_APPLIED_TEXT in message.inner_text()


def canonical_vacancy_url(url):
    parsed = urlparse(urljoin(config.BASE_URL, url))
    if parsed.hostname not in ("work.ua", "www.work.ua"):
        return None
    match = re.fullmatch(r"/(?:en/)?jobs/(\d+)/?", parsed.path)
    if match:
        return f"{config.BASE_URL}/jobs/{match.group(1)}/"
    return None


def get_vacancy_links(page, query):
    """Read vacancy cards on the current search page; query is used for logging."""
    cards = page.locator("#pjax-jobs-list h2 a[href]")
    links = []
    for href in cards.evaluate_all("els => els.map(e => e.getAttribute('href'))"):
        url = canonical_vacancy_url(href)
        if url and url not in links:
            links.append(url)
    return links


def get_all_vacancy_links(page, query, city="Вся Україна"):
    if city not in config.SEARCH_LOCATIONS:
        raise ValueError(f"Unknown search city in config.py: {city}")
    slug = config.SEARCH_LOCATIONS[city]
    location = f"{slug}-" if slug else ""
    url = f"{config.BASE_URL}/jobs-{location}{quote(query, safe='')}/"
    visited_pages = set()
    links = {}
    while url:
        if url in visited_pages:
            raise RuntimeError(f"Pagination loop detected: {url}")
        visited_pages.add(url)
        navigate(page, url)
        # Check the real selected location rather than assuming the URL applied it.
        page.locator("#search").wait_for(state="visible")
        page.locator("#pjax-jobs-list").wait_for(state="attached")
        region = page.locator("#city-id").input_value()
        selected_city = page.locator("#city").input_value().strip()
        if (slug and selected_city.casefold() != city.casefold()) or (not slug and region != "0"):
            raise RuntimeError(f"Search region unexpectedly changed: {selected_city} ({region})")
        # Observed on empty city searches: the site then inserts recommendations
        # from other cities into the same list. They are not this search's results.
        if page.locator(".ga-search-no-results").is_visible():
            print(f"No search results: {query} / {city}; other-city suggestions skipped", flush=True)
            break
        current_links = get_vacancy_links(page, query)
        links.update(dict.fromkeys(current_links))
        print(f"Search page {len(visited_pages)}: {len(current_links)} vacancies", flush=True)
        # Observed link contains a visible span 'Наступна' plus an icon.
        next_link = page.locator("a[href]").filter(
            has=page.get_by_text("Наступна", exact=True)
        )
        if not next_link.count():
            url = None
        else:
            url = urljoin(page.url, next_link.first.get_attribute("href"))
            if urlparse(url).hostname != "www.work.ua":
                raise RuntimeError(f"Unexpected pagination URL: {url}")
    return list(links)


def description_text(description):
    """Description text plus hidden contact/form link targets, so rules can see them."""
    text = description.inner_text().strip()
    links = []
    for href in description.locator("a[href]").evaluate_all("links => links.map(a => a.href)"):
        link = urlparse(href)
        if link.scheme == "mailto" or (link.scheme in ("http", "https") and
                link.hostname in {"docs.google.com", "forms.google.com", "forms.gle", "t.me", "telegram.me"}):
            if href not in text and href not in links:
                links.append(href)
    if links:
        text += "\n\n" + "\n".join(links)
    return text


def parse_vacancy(page, url, query):
    canonical_url = canonical_vacancy_url(url)
    if not canonical_url:
        raise ValueError(f"Invalid vacancy URL: {url}")
    navigate(page, canonical_url)
    if canonical_vacancy_url(page.url) != canonical_url:
        raise RuntimeError(f"Vacancy redirected to another page: {page.url}")
    title = page.locator("#h1-name")
    title.wait_for(state="visible")
    description = page.locator("#job-description")
    description.wait_for(state="visible")
    company = page.locator('a[href^="/jobs/by-company/"][title^="Робота в "]').first
    text = description_text(description)
    return {
        "workua_id": canonical_url.rstrip("/").rsplit("/", 1)[1],
        "title": title.inner_text().strip(),
        "company": company.inner_text().strip() if company.count() else None,
        "url": canonical_url,
        "description": text,
        "search_query": query,
    }


class VacancyExcluded(RuntimeError):
    pass


class VacancyRequiresAttention(RuntimeError):
    pass


def fill_cover_letter(modal, letter):
    hint = re.compile("супровідн|cover letter|сопроводительн", re.I)
    field = modal.locator("textarea").filter(visible=True)
    if not field.count():
        toggle = modal.get_by_text(hint).filter(visible=True)
        if toggle.count() == 1:
            toggle.click()
    candidates = modal.locator("textarea").filter(visible=True)
    named = modal.get_by_label(hint).and_(candidates)
    field = named if named.count() == 1 else candidates
    if field.count() != 1:
        raise VacancyRequiresAttention("У формы нет однозначного поля для сопроводительного письма.")
    if not named.count() and not modal.get_by_text(hint).filter(visible=True).count():
        raise VacancyRequiresAttention("Назначение текстового поля Work.ua не подтверждено.")
    maximum = field.get_attribute("maxlength")
    if maximum and maximum.isdigit() and len(letter) > int(maximum):
        raise VacancyRequiresAttention(f"Сопроводительное письмо длиннее лимита формы ({maximum}).")
    field.fill(letter)
    if field.input_value().replace("\r\n", "\n") != letter.replace("\r\n", "\n"):
        raise VacancyRequiresAttention("Work.ua изменил сопроводительное письмо при заполнении.")


def apply_to_vacancy(page, vacancy, *, letter="", resume_title="", on_submit=None, strict=None):
    """Submit once through Work.ua's UI; never retry a pending submission.

    on_submit runs right before the single click and records the attempt.
    strict (default: on_submit is given) sends anything unusual to manual
    review instead of waiting for a person in the browser.
    """
    strict = (on_submit is not None) if strict is None else strict
    if canonical_vacancy_url(page.url) != vacancy["url"]:
        navigate(page, vacancy["url"])
    wait_for_manual_checks(page)
    while any(link.is_visible() for link in page.locator("#loginIcon, #loginButton").all()):
        manual_action(page, "Sign into Work.ua manually, then return here.")
        navigate(page, vacancy["url"])
    if already_applied_on_page(page, vacancy):
        print("Work.ua confirms an earlier application; no new submission")
        return True

    button = page.locator('[data-open-react-send-resume-modal="true"]').first
    if not button.is_visible():
        if strict:
            raise VacancyRequiresAttention("На странице нет стандартной формы Work.ua. Проверьте способ отклика.")
        raise RuntimeError("apply button not found")
    button.click()
    modal = page.locator('[role="dialog"][aria-modal="true"]').first
    try:
        modal.wait_for(state="visible", timeout=10_000)
    except PlaywrightTimeoutError:
        wait_for_manual_checks(page)
        raise RuntimeError("Work.ua did not open the application form") from None

    # Work.ua's visible React modal has an aria-hidden ancestor. include_hidden
    # locates its semantic controls; normal clicks still verify actual visibility.
    saved_tab = modal.get_by_role(
        "tab", name="Вибрати збережене резюме", exact=True, include_hidden=True
    )
    if saved_tab.count() and saved_tab.get_attribute("aria-selected") != "true":
        saved_tab.click()
    resumes = modal.locator('input[type="radio"][name="resume"]')
    try:
        resumes.first.wait_for(state="attached", timeout=10_000)
    except PlaywrightTimeoutError:
        manual_action(page, "No saved resume found. Sign in or select a resume in the form.")
        if application_confirmed(page, vacancy):
            return True
        if not resumes.count():
            raise RuntimeError("no saved resume available") from None

    resume_title = resume_title or config.RESUME_TITLE
    if resume_title:
        selected_resume = modal.get_by_label(resume_title, exact=False)
        if selected_resume.count() != 1:
            raise RuntimeError(f"resume not found or ambiguous: {resume_title}")
    else:
        selected_resume = modal.locator('input[name="resume"]:checked')
        if not selected_resume.count():
            selected_resume = resumes.first
    if not selected_resume.is_checked():
        # The input is visually hidden; click its associated, visible label.
        label_text = selected_resume.evaluate("e => e.labels[0].innerText")
        modal.locator("label").filter(has_text=label_text).click()
    if not selected_resume.is_checked():
        raise RuntimeError("resume selection was not confirmed")

    # Do not add a job title to the resume or subscribe to similar vacancies.
    for name in ("attachJobPosition", "sendFamiliar"):
        checkbox = modal.locator(f'input[name="{name}"]')
        if checkbox.count() and checkbox.is_checked():
            checkbox.uncheck()
    submit = modal.get_by_role(
        "button", name="Надіслати", exact=True, include_hidden=True
    )
    if not submit.is_visible() or not submit.is_enabled():
        if strict:
            raise VacancyRequiresAttention("Отправка формы недоступна. Откройте вакансию и проверьте анкету.")
        raise RuntimeError("send button not available")
    if letter:
        fill_cover_letter(modal, letter)
    form = modal.locator("form")
    if not form.evaluate("form => form.checkValidity()"):
        if strict:
            raise VacancyRequiresAttention("В анкете Work.ua нужно заполнить дополнительные поля.")
        manual_action(page, "Work.ua requires additional form fields. Complete them manually.")
        if application_confirmed(page, vacancy):
            return True
        if not form.evaluate("form => form.checkValidity()"):
            raise RuntimeError("required application fields are incomplete")
    # Last look at the live page. If it cannot be re-read, the vacancy is not sent.
    title, description = page.locator("#h1-name"), page.locator("#job-description")
    if title.count() != 1 or description.count() != 1:
        raise VacancyRequiresAttention("Не удалось повторно проверить вакансию перед отправкой.")
    current = {**vacancy, "title": title.inner_text(), "description": description_text(description)}
    if reason := hard_exclusion(current):
        raise VacancyExcluded(reason)
    if instruction := special_instruction(current):
        raise VacancyRequiresAttention(f"Работодатель просит действия вне формы Work.ua: «{instruction}»")
    if on_submit:
        on_submit()
    submit.click()  # Exactly one click; a timeout must never trigger another send.
    deadline = time.monotonic() + config.PAGE_TIMEOUT_MS / 1000
    while time.monotonic() < deadline:
        if application_confirmed(page, vacancy):
            return True
        if challenge_visible(page):
            wait_for_manual_checks(page)
            deadline = time.monotonic() + config.PAGE_TIMEOUT_MS / 1000
        elif "/jobseeker/login/" in page.url:
            manual_action(page, "Work.ua requires login. Complete the pending application manually.")
            deadline = time.monotonic() + config.PAGE_TIMEOUT_MS / 1000
        page.wait_for_timeout(500)
    raise RuntimeError("Work.ua did not confirm sending; applied remains 0")
