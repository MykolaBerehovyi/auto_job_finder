"""One browser run at a time, plus a small unattended-run status file."""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os

import config


class AlreadyRunning(RuntimeError):
    pass


@contextmanager
def exclusive_run(path=None):
    """OS locks are released even after a crash; keep the lock file in place."""
    path = path or config.BASE_DIR / ".workua-run.lock"
    with path.open("a+b") as lock_file:
        lock_file.seek(0, os.SEEK_END)
        if not lock_file.tell():
            lock_file.write(b"0")
            lock_file.flush()
        lock_file.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise AlreadyRunning("Another Work.ua run is already active; this run was skipped.") from error
        try:
            yield
        finally:
            lock_file.seek(0)
            if os.name == "nt":
                msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def record_attention(error):
    config.LOG_DIR.mkdir(parents=True, exist_ok=True)
    path = config.LOG_DIR / "needs_attention.json"
    content = {
        "status": "needs_attention",
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "reason": error.reason,
        "url": error.url,
    }
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(content, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)
    return path


def clear_attention():
    (config.LOG_DIR / "needs_attention.json").unlink(missing_ok=True)


def read_attention():
    """Reading a saved stop reason must never prevent opening the launcher."""
    try:
        data = json.loads((config.LOG_DIR / "needs_attention.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    if isinstance(data, dict) and data.get("status") == "needs_attention":
        return data
    return None
