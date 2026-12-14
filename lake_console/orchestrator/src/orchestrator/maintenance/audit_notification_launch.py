"""Source of the private daily audit launcher. Deployment copies this file as run.py."""

import json
import os
import stat
import sys
from datetime import date, datetime
from pathlib import Path

LABEL = "cn.goldenshare.data-audit-notifications"
START = "GOLDENSHARE_DATA_AUDIT_NOTIFY_START_DATE"
WEBHOOK = "GOLDENSHARE_DATA_AUDIT_FEISHU_WEBHOOK_URL"
SECRET = "GOLDENSHARE_DATA_AUDIT_FEISHU_WEBHOOK_SECRET"


def launch_agent(project: Path, directory: Path) -> dict:
    """Build a per-user LaunchAgent without reading the credentials."""
    return {
        "Label": LABEL,
        "WorkingDirectory": str(project),
        "ProgramArguments": [str(project / ".venv/bin/python"), "-I", "-B", str(directory / "run.py"), "--once"],
        "StartCalendarInterval": [{"Minute": minute} for minute in range(0, 60, 10)],
        "StandardOutPath": str(directory / "summary.log"),
        "StandardErrorPath": str(directory / "activity.log"),
    }


def read_settings(directory: Path, *, directed: bool) -> dict[str, str]:
    folder = directory.stat()
    if folder.st_uid != os.getuid() or folder.st_mode & 0o077:
        raise PermissionError
    with (directory / "settings.json").open() as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise PermissionError
        settings = json.load(stream)
    start = settings[START]
    if date.fromisoformat(start).isoformat() != start:
        raise ValueError
    if directed:
        return {START: start}
    if set(settings) != {START, WEBHOOK, SECRET} or not all(
        isinstance(settings[k], str) and settings[k].strip() for k in (WEBHOOK, SECRET)
    ):
        raise ValueError
    return settings


def main():
    os.umask(0o077)
    args = sys.argv[1:]
    directed = len(args) == 2 and args[0] == "--reconcile-revision"
    if not directed and args != ["--once"]:
        return 2
    try:
        settings = read_settings(Path(__file__).parent, directed=directed)
        env = {k: os.environ[k] for k in ("HOME", "PATH", "TMPDIR", "LANG") if k in os.environ}
        os.execve(sys.executable, [
            sys.executable, "-I", "-B", "-m", "orchestrator.maintenance.daily_data_audit_notifications", *args,
        ], {**env, **settings})
    except (KeyError, TypeError, ValueError, OSError) as exc:
        print(json.dumps({"at": datetime.now().astimezone().isoformat(), "stage": "launch",
                          "status": "failed", "error": type(exc).__name__}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
