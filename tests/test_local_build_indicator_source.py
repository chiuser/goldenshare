"""Check that local Web and its preflight load the synchronized installation."""

import os
from pathlib import Path
import shutil
import subprocess

import pytest


LAUNCHER = Path(__file__).resolve().parents[1] / "scripts" / "local-build-and-run.sh"


@pytest.mark.parametrize(("options", "version", "sync_status"), [
    ((), "0.2.0+snapshot.g1", "0"),
    (("--install-python-deps",), "0.2.0+snapshot.g1", "0"),
    (("--indicator-version", "0.2.0"), "0.2.0", "0"),
    ((), "0.2.0+snapshot.g1", "42"),
])
def test_local_web_uses_the_installed_package(tmp_path, options, version, sync_status):
    scripts = tmp_path / "checkout" / "scripts"
    scripts.mkdir(parents=True)
    launcher = Path(shutil.copyfile(LAUNCHER, scripts / LAUNCHER.name))
    (scripts.parent / ".env.web.local").touch()
    venv = scripts.parent / ".venv" / "bin"
    venv.mkdir(parents=True)
    python = venv / "python"
    python.write_text('''#!/bin/bash
case "$1" in
  -I)
    echo "$*" >> "$TEST_LOG"
    if [[ "$3" == "scripts/technical_indicator_release.py" ]]; then
      echo "$TEST_VERSION"
      exit "$TEST_SYNC_STATUS"
    fi
    ;;
  -)
    exit 1
    ;;
  -m)
    echo "web interpreter=$0 path=${PYTHONPATH:-empty}"
    exit 7
    ;;
esac
''')
    python.chmod(0o755)
    (venv / "python3").symlink_to(python)
    (scripts / "release-preflight.sh").write_text('echo "preflight interpreter=$(command -v python3) path=${PYTHONPATH:-empty}"\n')
    log = tmp_path / "commands"
    result = subprocess.run(
        ["bash", str(launcher), "--web-only", "--skip-backend-compile", "--with-preflight", *options],
        cwd=tmp_path, env={**os.environ, "PYTHONPATH": "/stale-source", "TEST_LOG": str(log),
                           "TEST_VERSION": version, "TEST_SYNC_STATUS": sync_status,
                           "ENV_FILE": ".env.web.local", "INSTALL_PY_DEPS": "0", "INSTALL_FE_DEPS": "0"},
        capture_output=True, text=True, timeout=10,
    )
    calls = log.read_text().splitlines()
    sync = "-I -B scripts/technical_indicator_release.py sync"
    suffix = {"--indicator-version": " --version 0.2.0", "--install-python-deps": " --install-app"}
    assert calls[0] == sync + (suffix[options[0]] if options else "")
    if sync_status != "0":
        assert result.returncode == int(sync_status)
        assert len(calls) == 1 and "preflight interpreter=" not in result.stdout and "web interpreter=" not in result.stdout
        return
    assert result.returncode == 7, result.stdout + result.stderr
    assert calls[1] == f"-I -B scripts/check_technical_indicator_package.py --installed --expected-version {version}"
    assert f"preflight interpreter={venv / 'python3'} path=empty" in result.stdout
    assert f"web interpreter={venv / 'python3'} path=empty" in result.stdout
