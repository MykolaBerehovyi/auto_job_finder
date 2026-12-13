"""Local, read-only dashboard from SQLite and saved logs. No network or AI calls."""
import argparse
from collections import defaultdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import tempfile
import webbrowser

import config
from run_logging import redact


SUMMARY_FIELDS = {
    "Found": "found", "New vacancies": "new", "Already applied": "already_applied",
    "Applications sent": "sent", "Failed": "failed", "Excluded by AI": "excluded",
    "AI check failures": "ai_failed", "Search failures": "search_failed",
    "Requires attention": "manual",
}
VACANCY_URL = re.compile(r"https://www\.work\.ua/jobs/\d+/")


def read_database(path):
    """Never create a missing database; read both tables in one snapshot."""
    path = Path(path).resolve()
    if not path.is_file():
        return [], []
    connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=5)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("BEGIN")
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        jobs = [dict(row) for row in connection.execute("SELECT * FROM vacancies")] if "vacancies" in tables else []
        reviews = [dict(row) for row in connection.execute("SELECT * FROM ai_reviews")] if "ai_reviews" in tables else []
        for review in reviews:
            review.pop("fingerprint", None)
        return jobs, reviews
    finally:
        connection.close()


def parse_run(text, name):
    """Summaries count sends; attempts preserve errors even if later reconciled."""
    text = text.replace("\r\n", "\n")
    run = {"id": name, "started_at": None, "ended_at": None, "options": {},
           "summary": {value: 0 for value in SUMMARY_FIELDS.values()},
           "attempts": [], "errors": [], "exit_code": None, "kind": "service"}
    active = None
    for line in text.splitlines():
        if line.startswith("Started (UTC): "):
            run["started_at"] = line.partition(": ")[2]
        elif line.startswith("Ended (UTC): "):
            run["ended_at"] = line.partition(": ")[2]
        elif line.startswith("Run options: "):
            try:
                options = json.loads(line.partition(": ")[2])
                if isinstance(options, dict):
                    run["options"] = options
            except ValueError:
                pass
        elif line.startswith("Run result: "):
            try:
                run["exit_code"] = int(line.partition(": ")[2])
            except ValueError:
                pass
        elif match := re.match(r"Applying \[\d+/\d+\]: (.*)", line):
            active = {"title": match[1], "url": None, "status": "unknown", "reason": "",
                      "run_id": name, "at": None, "matched_by": None}
            run["attempts"].append(active)
        elif active and line.startswith("Vacancy URL: "):
            match = VACANCY_URL.fullmatch(line.partition(": ")[2].strip())
            if match:
                active.update(url=match[0], matched_by="url")
        elif active and line.startswith("Excluded before submission:"):
            active["status"] = "excluded"
        elif active and line == "Application sent":
            active["status"] = "sent"
        elif line.startswith("Application failed:"):
            reason = line.partition(":")[2].strip()
            if active:
                active.update(status="failed", reason=reason)
                if match := VACANCY_URL.search(reason):
                    active.update(url=match[0], matched_by="url")
            run["errors"].append(line)
        elif line.startswith(("Search failed", "Vacancy parsing failed", "AI analysis failed",
                              "Manual action required", "Browser cleanup failed", "Error:")):
            run["errors"].append(line)
        for label, field in (("Eligible for applications", "eligible"),
                             ("Application attempts", "attempts"), ("Application attempt cap", "cap")):
            if line.startswith(label + ": "):
                value = line.partition(": ")[2]
                if value.isdecimal():
                    run["summary"][field] = int(value)
        for label, field in SUMMARY_FIELDS.items():
            if match := re.fullmatch(re.escape(label) + r": (\d+)", line):
                run["summary"][field] = int(match[1])
    options = run["options"]
    if "PHASE 1 / 3" in text:
        if options.get("search_only") or (
                "search_only" not in options and "PHASE 2 / 3" not in text and "\nFinished\n" in text):
            run["kind"] = "search"
        elif options.get("dry_run") or "Dry run: application skipped" in text:
            run["kind"] = "dry_run"
        else:
            run["kind"] = "applications"
    elif "Manual action required:" in text:
        run["kind"] = "attention"
    if "Manual action required:" in text:
        run["status"] = "attention"
    elif run["exit_code"] == 130 or "Stopped by user." in text:
        run["status"] = "interrupted"
    elif run["ended_at"] and "\nFinished\n" in text:
        failed = run["exit_code"] or "Traceback" in text or any(
            run["summary"][key] for key in ("failed", "ai_failed", "search_failed"))
        run["status"] = "errors" if failed else "ok"
    elif run["ended_at"]:
        run["status"] = "errors" if run["exit_code"] or run["errors"] or "Traceback" in text else "service"
    else:
        run["status"] = "unfinished"
    for attempt in run["attempts"]:
        # Old transcripts have no per-attempt clock. Use run start, explicitly in the UI.
        attempt["at"] = run["started_at"]
    return run


def read_diagnostics(log_dir, warnings):
    batches = []
    for path in sorted(log_dir.glob("ai-*.json")):
        try:
            saved = json.loads(path.read_text(encoding="utf-8-sig"))
            response = saved.get("response") or {}
            usage = response.get("usage") or {}
            references = saved.get("vacancies") or {}
            model = saved.get("model") or response.get("model") or "unknown"
            # Whitelist fields; never embed raw API output, encrypted reasoning or config.
            batch = {"id": path.name, "at": saved.get("recorded_at"),
                     "run_id": re.split(r"[/\\]", saved.get("run_log") or "")[-1],
                     "model": model, "outcome": saved.get("outcome", "unknown"),
                     "error": saved.get("error", ""),
                     "vacancies": [{"url": v.get("url"), "title": v.get("title")}
                                   for v in references.values() if isinstance(v, dict)],
                     "input_tokens": usage.get("input_tokens"),
                     "output_tokens": usage.get("output_tokens"), "estimated_cost": None}
            # Same conservative standard-rate estimate already printed by ai_filter.
            # Unknown model prices remain unknown; this is not an OpenAI billing report.
            if model == "gpt-5-nano" and all(isinstance(batch[k], int) for k in ("input_tokens", "output_tokens")):
                batch["estimated_cost"] = (batch["input_tokens"] * .05 + batch["output_tokens"] * .40) / 1_000_000
            batches.append(batch)
        except (OSError, ValueError, TypeError, AttributeError) as error:
            warnings.append(f"Не прочитана ИИ-диагностика {path.name}: {type(error).__name__}")
    return batches


def read_schedule():
    if os.name != "nt":
        return {"available": False, "note": "Планировщик доступен в Windows"}
    command = (
        "$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.UTF8Encoding]::new(); "
        "$t=Get-ScheduledTask -TaskName 'WorkuaDailyApplications' -TaskPath '\\' -ErrorAction SilentlyContinue; "
        "if($null -eq $t){ @{available=$true;exists=$false}|ConvertTo-Json -Compress; exit }; "
        "$i=$t|Get-ScheduledTaskInfo; "
        "@{available=$true;exists=$true;state=[string]$t.State;"
        "next_run=$i.NextRunTime.ToString('o');last_run=$i.LastRunTime.ToString('o');"
        "last_result=$i.LastTaskResult;working_directory=$t.Actions[0].WorkingDirectory;"
        "start_boundary=$t.Triggers[0].StartBoundary;timezone=(Get-TimeZone).Id} | ConvertTo-Json -Compress"
    )
    try:
        result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                                capture_output=True, encoding="utf-8-sig", errors="replace", timeout=15,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if result.returncode:
            return {"available": False, "note": "Не удалось прочитать Планировщик Windows"}
        schedule = json.loads(result.stdout)
        if schedule.get("exists"):
            schedule["this_project"] = os.path.normcase(os.path.abspath(schedule.get("working_directory") or ".")) == os.path.normcase(str(config.BASE_DIR))
        schedule["checked_at"] = datetime.now(timezone.utc).isoformat()
        return schedule
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {"available": False, "note": "Планировщик временно недоступен"}


def build_snapshot(db_path=None, log_dir=None, include_schedule=True):
    db_path = Path(db_path or config.DB_PATH)
    log_dir = Path(log_dir or config.LOG_DIR)
    warnings = []
    jobs, reviews = read_database(db_path)
    batches = read_diagnostics(log_dir, warnings)
    runs = []
    for path in sorted(log_dir.glob("run-*.log")):
        try:
            run = parse_run(path.read_text(encoding="utf-8-sig", errors="replace"), path.name)
            run["log_url"] = path.resolve().as_uri()
            runs.append(run)
        except OSError:
            warnings.append(f"Не прочитан лог {path.name}")
    # Link older transcript entries only where the title has a unique candidate.
    # Keep the provenance so users can distinguish it from an explicit URL.
    by_title = defaultdict(set)
    for job in jobs:
        by_title[job.get("title")].add(job["url"])
    for run in runs:
        run["batches"] = [batch for batch in batches if batch["run_id"] == run["id"]]
        for attempt in run["attempts"]:
            if not attempt["url"] and len(by_title[attempt["title"]]) == 1:
                attempt.update(url=next(iter(by_title[attempt["title"]])), matched_by="title")
    for job in jobs:
        job["reviews"] = [review for review in reviews if review["url"] == job["url"]]
        job["attempts"] = [attempt for run in runs for attempt in run["attempts"] if attempt["url"] == job["url"]]
    attention = None
    try:
        saved = json.loads((log_dir / "needs_attention.json").read_text(encoding="utf-8-sig"))
        attention = {key: saved.get(key) for key in ("recorded_at", "reason", "url")}
    except FileNotFoundError:
        pass
    except (OSError, ValueError, AttributeError):
        warnings.append("Не удалось прочитать needs_attention.json")
    modes = [{"id": key, "name": value["name"], "ai": bool((value.get("ai_prompt") or "").strip())}
             for key, value in config.MODES.items()]
    for mode in sorted({review["mode"] for review in reviews} - set(config.MODES)):
        modes.append({"id": mode, "name": mode + " (архив)", "ai": True})
    return {"generated_at": datetime.now(timezone.utc).isoformat(),
            "database_exists": db_path.is_file(), "jobs": jobs, "runs": runs, "batches": batches,
            "modes": modes, "default_mode": config.DEFAULT_MODE, "attention": attention,
            "schedule": read_schedule() if include_schedule else None, "warnings": warnings,
            "sources": {"database": str(db_path.resolve()), "logs": str(log_dir.resolve())}}


def safe_json(data):
    # Prevent vacancy text such as </script> from escaping the inert JSON element.
    return redact(json.dumps(data, ensure_ascii=False)).replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")


def write_report(output=None, *, include_schedule=True):
    output = Path(output or config.DB_PATH.parent / "reports" / "statistics.html")
    snapshot = build_snapshot(include_schedule=include_schedule)
    template = (config.BASE_DIR / "assets" / "statistics.html").read_text(encoding="utf-8")
    html = template.replace("__WORKUA_SNAPSHOT__", safe_json(snapshot))
    output.parent.mkdir(parents=True, exist_ok=True)
    # An open page always sees a complete snapshot, even during a background refresh.
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", suffix=".tmp", dir=output.parent,
                                         encoding="utf-8", delete=False) as file:
            temporary = Path(file.name)
            file.write(html)
        os.replace(temporary, output)
    finally:
        if temporary and temporary.exists():
            temporary.unlink()
    return output.resolve()


def refresh_after_run(log_path):
    """Optional report failure must never affect application results or exit code."""
    try:
        if "PHASE 1 / 3" in Path(log_path).read_text(encoding="utf-8", errors="replace"):
            write_report(include_schedule=False)
    except Exception as error:
        try:
            (config.LOG_DIR / "statistics-error.log").write_text(redact(str(error)), encoding="utf-8")
        except OSError:
            pass


def main(argv=None):
    parser = argparse.ArgumentParser(description="Open local Work.ua statistics without running the bot")
    parser.add_argument("--no-open", action="store_true", help="generate report without opening a browser")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    path = write_report(args.output)
    print(f"Статистика: {path}")
    print("Данные только прочитаны. Work.ua и OpenAI не вызываются.")
    if not args.no_open:
        webbrowser.open(path.as_uri())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
