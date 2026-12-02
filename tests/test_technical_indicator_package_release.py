import subprocess
from importlib.machinery import ModuleSpec

import pytest

from scripts import check_technical_indicator_package as release


@pytest.fixture
def source_tree(tmp_path):
    source = tmp_path / release.PACKAGE
    source.mkdir(parents=True)
    (source / "__init__.py").write_text("REGISTRY = ('ma', 'macd')\n")
    (source / "query.sql").write_text("SELECT 2\n")
    (tmp_path / release.PROJECT / "pyproject.toml").write_text('[project]\nversion = "0.1.0"\n')
    return tmp_path


def git(root, *args):
    return subprocess.check_output(
        ["git", "-c", "user.email=test@example.com", "-c", "user.name=Test", *args],
        cwd=root, text=True,
    ).strip()


def test_committed_package_changes_require_a_new_version(source_tree):
    git(source_tree, "init", "-q")
    git(source_tree, "add", str(release.PROJECT))
    git(source_tree, "commit", "-qm", "package baseline")
    baseline = git(source_tree, "rev-parse", "HEAD")

    release.check_version_bump(source_tree, baseline, "0.1.0")
    (source_tree / release.PACKAGE / "query.sql").write_text("SELECT 3\n")
    git(source_tree, "commit", "-qam", "update SQL")
    with pytest.raises(ValueError, match="must advance beyond 0.1.0"):
        release.check_version_bump(source_tree, baseline, "0.1.0")

    (source_tree / release.PROJECT / "pyproject.toml").write_text('[project]\nversion = "0.2.0"\n')
    git(source_tree, "commit", "-qam", "advance release")
    release.check_version_bump(source_tree, baseline, "0.2.0")


def test_both_consumer_pins_and_locks_agree(source_tree):
    for consumer in release.CONSUMERS:
        path = source_tree / consumer
        path.mkdir(parents=True, exist_ok=True)
        (path / "pyproject.toml").write_text(
            """[project]\ndependencies = ["goldenshare-technical-indicators==0.1.0; python_version >= '3.13'"]\n"""
        )
        (path / "uv.lock").write_text(
            '[[package]]\nname = "goldenshare-technical-indicators"\nversion = "0.1.0"\n'
        )
    assert release.check_versions(source_tree) == "0.1.0"

    dg_lock = source_tree / "lake_console/orchestrator/uv.lock"
    dg_lock.write_text(dg_lock.read_text().replace("0.1.0", "0.0.1"))
    with pytest.raises(ValueError, match="lake_console/orchestrator/uv.lock"):
        release.check_versions(source_tree)


def test_matching_version_can_still_load_stale_or_incomplete_content(source_tree, monkeypatch):
    target = source_tree / "site-packages" / release.MODULE
    target.mkdir(parents=True)
    origin = target / "__init__.py"
    monkeypatch.setattr(release.metadata, "version", lambda _: "0.1.0")
    monkeypatch.setattr(release.util, "find_spec", lambda name: ModuleSpec(name, None, origin=str(origin)))
    origin.write_text("REGISTRY = ('ma',)\n")
    with pytest.raises(ValueError, match=r"__init__\.py, query\.sql"):
        release.check_installed(source_tree, "0.1.0")

    origin.write_text("REGISTRY = ('ma', 'macd')\n")
    with pytest.raises(ValueError, match=r"query\.sql"):
        release.check_before_install(source_tree, "0.1.0")

    release.check_before_install(source_tree, "0.2.0")
    (target / "query.sql").write_text("SELECT 2\n")
    release.check_before_install(source_tree, "0.1.0")
    release.check_installed(source_tree, "0.1.0")
