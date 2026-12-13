import argparse
import json
import random
import time
import os
import sys

from playwright.sync_api import sync_playwright

import config
import database
import workua
import ai_filter
import job_workflow
import workflow_store
from run_logging import capture_run
from browser import ManualActionRequired, open_browser, open_manual_login, unattended_mode
from runtime_control import AlreadyRunning, clear_attention, exclusive_run, record_attention
from vacancy_rules import hard_exclusion, special_instruction


def effective_limit(limit):
    """Attempts per run never exceed the hard ceiling, whatever the settings or CLI say."""
    ceiling = config.HARD_MAX_APPLICATIONS_PER_RUN
    return ceiling if limit is None else min(limit, ceiling)


def submission_block(vacancy):
    """Last deterministic gate before the form is opened, for every mode and entry point.

    Returns (kind, reason) or None. It does not depend on the AI review or its cache.
    """
    state = workflow_store.read_job(vacancy["url"])
    if state.get("submission"):
        return "manual", ("Предыдущая отправка не подтверждена или уже выполнена. "
                          "Проверьте историю откликов Work.ua; автоповтор отключён.")
    if reason := hard_exclusion(vacancy):
        return "excluded", reason
    if state.get("form_issue"):
        return "manual", state["form_issue"]
    if instruction := special_instruction(vacancy):
        return "manual", f"Работодатель просит действия вне формы Work.ua: «{instruction}»"
    return None


def run(page, *, mode=None, mode_id="unfiltered", dry_run=False, search_only=False,
        limit=None, max_vacancies=None, vacancy_url=None):
    requested_limit, limit = limit, effective_limit(limit)
    if requested_limit is not None and requested_limit > limit:
        print(f"Application attempt limit lowered from {requested_limit} to {limit}", flush=True)
    if mode is None:
        mode = {"queries": config.SEARCH_QUERIES, "cities": ["Вся Україна"]}
    stats = {"found": 0, "new": 0, "already_applied": 0, "sent": 0,
             "failed": 0, "search_failed": 0, "excluded": 0, "ai_failed": 0, "manual": 0}
    use_workflow = bool(mode.get("workflow"))
    settings = workflow_store.load_settings() if use_workflow else None
    found = {}
    pending = []
    attempts = 0
    eligible = 0
    try:
        if not search_only and not dry_run and limit == 0:
            print("Application attempt limit reached")
            return stats
        print("\nPHASE 1 / 3 — Collecting vacancies", flush=True)
        if vacancy_url:
            saved = database.get_vacancy(vacancy_url)
            if not saved:
                raise ValueError("Сначала соберите вакансию через поиск.")
            found[vacancy_url] = saved["search_query"]
        for query in (() if vacancy_url else mode["queries"]):
            for city in mode.get("cities", config.DEFAULT_CITIES):
                print(f"\nSearching: {query} / {city}", flush=True)
                try:
                    links = workua.get_all_vacancy_links(page, query, city)
                    for url in links:
                        found.setdefault(url, query)
                except ManualActionRequired:
                    raise
                except Exception as error:
                    stats["search_failed"] += 1
                    print(f"Search failed ({query} / {city}): {error}", flush=True)
        stats["found"] = len(found)
        print(f"\nFound {len(found)} unique vacancies", flush=True)
        if search_only:
            return stats
        for index, (url, query) in enumerate(found.items(), 1):
            if max_vacancies is not None and index > max_vacancies:
                print("Vacancy inspection limit reached")
                break
            try:
                existing = database.get_vacancy(url)
                if existing and existing["applied"] and not (dry_run and vacancy_url):
                    print(f"\n[{index}/{len(found)}] {existing['title'] or url}")
                    print("Already applied\nSkipping")
                    stats["already_applied"] += 1
                    continue
                vacancy = workua.parse_vacancy(page, url, query)
                print(f"\n[{index}/{len(found)}] {vacancy['title']}", flush=True)
                if not existing or use_workflow:
                    database.save_vacancy(vacancy)
                if not existing:
                    stats["new"] += 1
                    print("New vacancy\nSaved to DB")
                if not dry_run and workua.already_applied_on_page(page, vacancy):
                    if use_workflow:
                        workflow_store.confirm_submission(url)
                    else:
                        database.mark_as_applied(url)
                    stats["already_applied"] += 1
                    print("Work.ua confirms an earlier application\nSkipping")
                    continue
                pending.append(vacancy)
            except ManualActionRequired:
                raise
            except Exception as error:
                stats["failed"] += 1
                print(f"Vacancy parsing failed: {url}: {error}", flush=True)

        print("\nPHASE 2 / 3 — Exclusion checks", flush=True)
        prompt = mode.get("ai_prompt")
        if use_workflow and prompt:
            pending = review_pending(pending, settings, stats)
        elif prompt and prompt.strip():
            pending, stats["excluded"], stats["ai_failed"] = ai_filter.filter_vacancies(
                pending, mode_id, prompt
            )
        else:
            print("This mode has no AI prompt; AI checks are disabled")
        eligible = len(pending)
        print(f"\nPHASE 3 / 3 — Applications ({eligible} allowed)", flush=True)
        for index, vacancy in enumerate(pending, 1):
            if dry_run:
                print(f"Dry run: application skipped — {vacancy['title']}")
                continue
            if limit is not None and attempts >= limit:
                print("Application attempt limit reached")
                break
            blocked = submission_block(vacancy)
            if blocked:
                kind, reason = blocked
                if kind == "excluded":
                    workflow_store.save_review(vacancy["url"], "", {"exclude": True, "manual": False,
                        "fit": "mismatch", "reason": reason, "evidence": "", "next_step": "", "letter": ""})
                    stats["excluded"] += 1
                    print(f"Excluded before submission: {vacancy['url']}: {reason}", flush=True)
                else:
                    if not workflow_store.read_job(vacancy["url"]).get("submission"):
                        workflow_store.mark_form_issue(vacancy["url"], reason)
                    stats["manual"] += 1
                    print(f"Vacancy requires attention: {vacancy['url']}: {reason}", flush=True)
                continue
            attempts += 1
            print(f"\nApplying [{index}/{len(pending)}]: {vacancy['title']}", flush=True)
            print(f"Vacancy URL: {vacancy['url']}", flush=True)
            try:
                # The parse phase may have opened another vacancy. The existing
                # apply function returns to this URL and rechecks Work.ua's status.
                if use_workflow:
                    sent = workua.apply_to_vacancy(
                        page, vacancy, letter=vacancy["letter"], resume_title=settings["workua_resume"],
                        on_submit=lambda: workflow_store.start_submission(
                            vacancy["url"], vacancy["letter"], settings["workua_resume"]
                        )
                    )
                else:
                    # No cover letter or AI here, but the attempt is still recorded before the
                    # click, so an unconfirmed send is never repeated by a later run.
                    sent = workua.apply_to_vacancy(
                        page, vacancy, strict=False,
                        on_submit=lambda: workflow_store.start_submission(vacancy["url"], "", "")
                    )
                if sent:
                    previous = (use_workflow and workflow_store.read_job(vacancy["url"]).get("submission") != "pending")
                    if use_workflow:
                        workflow_store.confirm_submission(vacancy["url"])
                    else:
                        database.mark_as_applied(vacancy["url"])
                    if previous:
                        stats["already_applied"] += 1
                    else:
                        stats["sent"] += 1
                        print("Application sent", flush=True)
                else:
                    workflow_store.mark_unconfirmed(vacancy["url"])
                    stats["failed"] += 1
                    print("Application failed: no confirmation from Work.ua", flush=True)
            except workua.VacancyExcluded as error:
                workflow_store.save_review(vacancy["url"], "", {"exclude": True, "manual": False,
                    "fit": "mismatch", "reason": str(error), "evidence": "", "next_step": "", "letter": ""})
                stats["excluded"] += 1
                print(f"Excluded before submission: {vacancy['url']}: {error}", flush=True)
            except workua.VacancyRequiresAttention as error:
                workflow_store.mark_form_issue(vacancy["url"], str(error))
                stats["manual"] += 1
                print(f"Vacancy requires attention: {vacancy['url']}: {error}", flush=True)
            except workflow_store.SubmissionAlreadyStarted as error:
                stats["manual"] += 1
                print(f"Vacancy requires attention: {vacancy['url']}: {error}", flush=True)
            except ManualActionRequired:
                raise
            except Exception as error:
                stats["failed"] += 1
                print(f"Application failed: {vacancy['url']}: {error}", flush=True)
            time.sleep(random.uniform(*config.APPLICATION_DELAY))
        return stats
    finally:
        print("\nFinished")
        for label, key in (
            ("Found", "found"), ("New vacancies", "new"),
            ("Already applied", "already_applied"), ("Applications sent", "sent"),
            ("Failed", "failed"),
            ("Excluded by AI", "excluded"), ("AI check failures", "ai_failed"),
        ):
            print(f"{label}: {stats[key]}", flush=True)
        if not dry_run and not search_only:
            print(f"Eligible for applications: {eligible}", flush=True)
            print(f"Application attempts: {attempts}", flush=True)
            if limit is not None:
                print(f"Application attempt cap: {limit}", flush=True)
        if stats["manual"]:
            print(f"Requires attention: {stats['manual']}", flush=True)
        if stats["search_failed"]:
            print(f"Search failures: {stats['search_failed']}", flush=True)


def review_pending(vacancies, settings, stats):
    ready = []
    for vacancy in vacancies:
        url = vacancy["url"]
        state = workflow_store.read_job(url)
        if state.get("submission"):
            stats["manual"] += 1
            continue
        try:
            review = job_workflow.assess(vacancy, settings)
        except Exception as error:
            stats["ai_failed"] += 1
            print(f"AI analysis failed: {url}: {error}", flush=True)
            continue
        if review["exclude"] or review["fit"] == "mismatch":
            stats["excluded"] += 1
            continue
        if review["manual"] or state.get("form_issue") or review["fit"] == "review":
            stats["manual"] += 1
            continue
        letter = ""
        if settings["include_letter"]:
            letter = (state.get("draft") or review["letter"]).strip()
            if not letter:
                print(f"Vacancy requires attention: {url}: Письмо включено, но черновик отсутствует.", flush=True)
                stats["manual"] += 1
                continue
        ready.append({**vacancy, "letter": letter})
    return ready


def nonnegative_int(value):
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("must be zero or greater")
    return number


def _main(argv=None):
    parser = argparse.ArgumentParser(description="Work.ua applications with configurable search modes")
    parser.add_argument("--mode", choices=list(config.MODES), default=config.DEFAULT_MODE)
    parser.add_argument("--no-ai", action="store_true", help="disable this mode's AI exclusion checks")
    parser.add_argument("--list-modes", action="store_true", help="show configured modes without launching a browser")
    parser.add_argument("--cities", nargs="+", choices=list(config.SEARCH_LOCATIONS),
                        help="override this mode's locations")
    parser.add_argument("--dry-run", action="store_true", help="save vacancies without applying")
    parser.add_argument("--login", action="store_true", help="open Work.ua for manual login only")
    parser.add_argument("--unattended", action="store_true",
                        help="stop with status 2 instead of waiting for manual browser actions")
    parser.add_argument("--search-only", action="store_true", help="collect URLs without opening vacancies")
    parser.add_argument("--limit", type=nonnegative_int, default=argparse.SUPPRESS,
                        help="maximum application attempts; defaults to config.py")
    parser.add_argument("--max-vacancies", type=nonnegative_int,
                        help="maximum vacancies to inspect, useful for a short dry run")
    parser.add_argument("--vacancy", help="process one saved Work.ua vacancy")
    args = parser.parse_args(argv)
    if args.vacancy:
        if workua.canonical_vacancy_url(args.vacancy) != args.vacancy:
            parser.error("invalid Work.ua vacancy URL")
        if args.no_ai or args.mode != config.DEFAULT_MODE:
            parser.error("individual applications require the civilian filter")
    if args.list_modes:
        for mode_id, mode in config.MODES.items():
            print(f"{mode_id}: {mode['name']} / AI: {bool(mode.get('ai_prompt'))}")
        return 0
    print("Run options: " + json.dumps({
        "mode": args.mode, "no_ai": args.no_ai, "dry_run": args.dry_run,
        "search_only": args.search_only, "unattended": args.unattended, "login": args.login,
    }), flush=True)
    if args.login:
        try:
            with exclusive_run(), unattended_mode(args.unattended):
                try:
                    return open_manual_login()
                except ManualActionRequired as error:
                    record_attention(error)
                    raise
        except ManualActionRequired as error:
            print(f"Manual action required: {error.reason}\nURL: {error.url}", flush=True)
            print(f"Attention details: {config.LOG_DIR / 'needs_attention.json'}", flush=True)
            return 2
        except AlreadyRunning as error:
            print(str(error), flush=True)
            return 3
    mode = config.MODES[args.mode].copy()
    mode.setdefault("cities", config.DEFAULT_CITIES.copy())
    if args.cities:
        mode["cities"] = args.cities
    if args.no_ai:
        mode["ai_prompt"] = None
        mode["workflow"] = False
    if not mode.get("queries") or not mode.get("cities"):
        parser.error("the selected mode requires queries and at least one city")
    if any(city not in config.SEARCH_LOCATIONS for city in mode["cities"]):
        parser.error("add each mode city to SEARCH_LOCATIONS in config.py")
    if mode.get("ai_prompt") and not args.search_only and not args.login:
        if not os.environ.get(config.AI_KEY_ENV, "").strip():
            parser.error("OPENAI_API_KEY is missing in .env. Use a mode without a prompt or --no-ai.")
    try:
        with exclusive_run(), unattended_mode(args.unattended):
            database.init_db()
            default_limit = (workflow_store.load_settings()["limit"]
                             if mode.get("workflow") and not args.search_only else config.MAX_APPLICATIONS_PER_RUN)
            limit = getattr(args, "limit", default_limit)
            if limit is not None and limit < 0:
                parser.error("Лимит попыток не может быть отрицательным.")
            with sync_playwright() as playwright:
                context = open_browser(playwright)
                try:
                    page = context.pages[0] if context.pages else context.new_page()
                    result = run(page, mode=mode, mode_id=args.mode, dry_run=args.dry_run,
                                 search_only=args.search_only, limit=limit,
                                 max_vacancies=args.max_vacancies, vacancy_url=args.vacancy)
                    failed = result["failed"] or result["search_failed"] or result["ai_failed"]
                    if not failed and not args.dry_run and not args.search_only:
                        clear_attention()
                    return 1 if failed else 0
                except ManualActionRequired as error:
                    # Write while holding the run lock, before another run can
                    # resolve the problem and clear this status file.
                    record_attention(error)
                    raise
                finally:
                    run_error = sys.exception()
                    try:
                        context.close()
                    except Exception as error:
                        # Ctrl+C can also stop the Playwright driver on Windows.
                        if "closed" not in str(error).lower():
                            if run_error is None:
                                raise
                            print(f"Browser cleanup failed: {error}", flush=True)
    except ManualActionRequired as error:
        print(f"Manual action required: {error.reason}\nURL: {error.url}", flush=True)
        print(f"Attention details: {config.LOG_DIR / 'needs_attention.json'}", flush=True)
        print("Unattended run stopped; no input is required by this process.", flush=True)
        print("Отклики остановлены: требуется ручное действие в браузере.", flush=True)
        print("Откройте run.bat → 4, пройдите проверку Work.ua и закройте окна профиля бота.", flush=True)
        print("Затем run.bat → 3: проверка поиска без ИИ и отправки откликов.", flush=True)
        return 2
    except AlreadyRunning as error:
        print(str(error), flush=True)
        return 3
    except KeyboardInterrupt:
        print("\nStopped by user. Saved vacancies remain in SQLite.")
        return 130


def main(argv=None):
    with capture_run() as log_path:
        status = _main(argv)
        print(f"Run result: {status}", flush=True)
    # Reporting is optional and must not change bot results or database contents.
    try:
        from stats_report import refresh_after_run
        refresh_after_run(log_path)
    except Exception:
        pass
    return status


if __name__ == "__main__":
    raise SystemExit(main())
