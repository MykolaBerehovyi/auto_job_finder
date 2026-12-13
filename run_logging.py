"""Persistent console transcripts and AI diagnostics; standard library only."""
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from datetime import datetime, timezone
import json
import os
import re
import shutil
import sys
import traceback
from uuid import uuid4

import config

_active_log = None


def redact(text):
    key = os.environ.get(config.AI_KEY_ENV, "").strip()
    if key:
        text = text.replace(key, "[REDACTED]")
    return re.sub(r"sk-[A-Za-z0-9_-]{12,}", "[REDACTED]", text)


class Tee:
    def __init__(self, stream, logfile):
        self.stream, self.logfile = stream, logfile

    def write(self, text):
        safe = redact(text)
        self.stream.write(safe)
        self.logfile.write(safe)
        self.logfile.flush()
        return len(text)

    def flush(self):
        self.stream.flush()
        self.logfile.flush()

    def __getattr__(self, name):
        return getattr(self.stream, name)


@contextmanager
def capture_run():
    global _active_log
    if _active_log is not None:
        yield _active_log
        return
    config.LOG_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    path = config.LOG_DIR / f"run-{stamp}-{os.getpid()}.log"
    _active_log = path
    try:
        with path.open("w", encoding="utf-8", buffering=1) as logfile, \
                open(os.devnull, "w", encoding="utf-8") as quiet:
            # pythonw.exe has no console: stdout/stderr are None there.
            with redirect_stdout(Tee(sys.stdout or quiet, logfile)), \
                    redirect_stderr(Tee(sys.stderr or quiet, logfile)):
                print(f"Log file: {path}", flush=True)
                print(f"Started (UTC): {datetime.now(timezone.utc).isoformat()}", flush=True)
                try:
                    yield path
                except BaseException:
                    logfile.write(redact(traceback.format_exc()))
                    raise
                finally:
                    print(f"Ended (UTC): {datetime.now(timezone.utc).isoformat()}", flush=True)
    finally:
        # Also preserve the most recent failed run when an exception propagates.
        try:
            if path.exists():
                shutil.copyfile(path, config.LOG_DIR / "latest.log")
        finally:
            _active_log = None


def save_ai_diagnostic(data):
    config.LOG_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    path = config.LOG_DIR / f"ai-{stamp}-{uuid4().hex[:8]}.json"
    content = {"recorded_at": datetime.now(timezone.utc).isoformat(),
               "run_log": str(_active_log) if _active_log else None, **data}
    path.write_text(redact(json.dumps(content, ensure_ascii=False, indent=2)), encoding="utf-8")
    return path
