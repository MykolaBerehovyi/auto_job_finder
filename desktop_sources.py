"""Work.ua integration for the desktop app.

Future sources implement snapshot() and start(action). Only this adapter knows
about Work.ua's database, logs, scheduler and command line.
"""
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

import config
import stats_report
import workflow_store
from job_workflow import special_instruction
from vacancy_rules import hard_exclusion


BLOCKED_STATUSES = ("Исключена", "Отправка не подтверждена")


def application_allowed(job):
    """Single-vacancy sends only for vacancies that need no manual decision."""
    return not (job.get("applied") or job.get("attention") or job.get("status") in BLOCKED_STATUSES)


class WorkuaSource:
    name = "Work.ua"
    report_path = config.DB_PATH.parent / "reports" / "statistics.html"

    def is_login_ready(self, line):
        return "Войдите в Work.ua вручную" in line

    def snapshot(self):
        snapshot = stats_report.build_snapshot()
        runs = [
            run for run in snapshot["runs"]
            if not run["options"].get("login") and run["status"] != "service"
        ]
        jobs = []
        workflow = workflow_store.read_rows()
        include_letters = workflow_store.load_settings()["include_letter"]
        for row in snapshot["jobs"]:
            review = next((r for r in row["reviews"] if r["mode"] == snapshot["default_mode"]), None)
            attempt = row["attempts"][-1] if row["attempts"] else {}
            state = workflow.get(row["url"], {})
            assessment = state.get("review") or {}
            blocked_reason = hard_exclusion(row)
            evidence = assessment.get("evidence") or special_instruction(row)
            form_issue = state.get("form_issue")
            if (include_letters and assessment and not assessment.get("exclude")
                    and assessment.get("fit") != "mismatch" and not assessment.get("manual")
                    and not any((state.get("draft"), assessment.get("letter")))):
                form_issue = form_issue or "Письмо включено, но черновик отсутствует. Откройте «Письмо»."
            needs_attention = bool(not row["applied"] and (
                state.get("submission") == "pending" or form_issue or evidence or assessment.get("manual")
                or assessment.get("fit") == "review"
            ))
            if row["applied"]:
                status = "Отклик подтверждён"
            elif state.get("submission") == "pending" or attempt.get("status") in ("failed", "unknown"):
                status = "Отправка не подтверждена"
            elif blocked_reason or attempt.get("status") == "excluded":
                status = "Исключена"
            elif needs_attention:
                status = "Требует внимания"
            elif assessment.get("exclude") or assessment.get("fit") == "mismatch" or (
                    not assessment and review and review["excluded"]):
                status = "Исключена"
            elif assessment or review:
                status = "Прошла ИИ-фильтр"
            else:
                status = "Собрана"
            jobs.append({
                "url": row["url"], "title": row.get("title") or "Без названия",
                "company": row.get("company") or "—", "description": row.get("description") or "",
                "status": status, "reason": "\n".join(filter(None, [
                    ("Нынешний фильтр исключает эту вакансию. " + blocked_reason
                     if row["applied"] and blocked_reason else blocked_reason)
                    or assessment.get("reason") or (review.get("reason") if review else None),
                    form_issue or assessment.get("next_step"), evidence, attempt.get("reason"),
                ])),
                "created_at": row.get("created_at") or "",
                "applied": bool(row["applied"]), "attention": needs_attention,
                "fit": assessment.get("fit", "unknown"),
                "sent_letter": state.get("sent_letter") if state.get("submission") == "confirmed" else None,
            })
        return {
            "jobs": sorted(jobs, key=lambda job: job["created_at"], reverse=True),
            "last_run": runs[-1] if runs else None,
            "runs": list(reversed(runs)),
            "attention": self.describe_attention(snapshot["attention"]),
            "schedule": snapshot["schedule"],
            "warnings": snapshot["warnings"],
        }

    def describe_attention(self, attention):
        if not attention:
            return None
        reason = attention.get("reason") or ""
        reason_text = {
            "Sign into Work.ua manually, then return here.":
                "Сессия Work.ua закончилась. Откройте вход и авторизуйтесь.",
            "Work.ua requires login. Complete the pending application manually.":
                "Work.ua запросил вход при отправке. После входа проверьте историю откликов.",
            "Work.ua is showing a CAPTCHA or connection check.":
                "Work.ua запросил проверку браузера. Откройте вход и пройдите её вручную.",
        }
        return {**attention, "reason": reason_text.get(reason, reason)}

    def start(self, action, vacancy_url=None):
        arguments = {
            "login": ("main.py", "--login"),
            "run": ("main.py", "--unattended"),
            "scan": ("main.py", "--unattended", "--dry-run", "--no-ai"),
            "review": ("main.py", "--unattended", "--dry-run"),
            "apply_one": ("main.py", "--unattended", "--limit", "1", "--vacancy", vacancy_url),
            "report": ("stats_report.py", "--no-open", "--output", str(self.report_path)),
        }[action]
        if action == "review" and vacancy_url:
            arguments += ("--vacancy", vacancy_url)
        python = Path(sys.executable)
        if os.name == "nt" and python.name.lower() == "pythonw.exe":
            python = python.with_name("python.exe")
        return subprocess.Popen(
            [str(python), "-X", "utf8", "-u", *arguments],
            cwd=config.BASE_DIR,
            stdin=subprocess.PIPE if action == "login" else subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

    def schedule(self, action, at="05:00"):
        result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-File",
                                 str(config.BASE_DIR / "schedule.ps1"), "-Action", action, "-Time", at],
                                cwd=config.BASE_DIR, capture_output=True, timeout=35,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if result.returncode:
            raise RuntimeError("Планировщик Windows не применил расписание. Проверьте права и существующую задачу.")

    def vacancy_url(self, url):
        parsed = urlsplit(url)
        if parsed.scheme == "https" and parsed.netloc in ("work.ua", "www.work.ua"):
            return url
        return None


def available_sources():
    return {"workua": WorkuaSource()}

