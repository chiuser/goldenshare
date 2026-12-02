import json
import subprocess
from importlib.machinery import ModuleSpec
from pathlib import Path
from zipfile import ZipFile

import pytest

from scripts import check_technical_indicator_package as release
from scripts import technical_indicator_release as pipeline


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
    monkeypatch.setattr(release.sysconfig, "get_path", lambda _: str(target.parent))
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
    monkeypatch.setattr(release.sysconfig, "get_path", lambda _: str(source_tree / "other-venv"))
    with pytest.raises(ValueError, match="Expected an installed wheel"):
        release.check_installed(source_tree, "0.1.0")
    release.check_before_install(source_tree, "0.1.0")


@pytest.fixture
def candidate(source_tree):
    for consumer in release.CONSUMERS:
        path = source_tree / consumer
        path.mkdir(parents=True, exist_ok=True)
        (path / "pyproject.toml").write_text(
            """[project]\ndependencies = ["goldenshare-technical-indicators==0.1.0; python_version >= '3.13'"]\n"""
        )
        (path / "uv.lock").write_text(
            '[[package]]\nname = "goldenshare-technical-indicators"\nversion = "0.1.0"\n'
        )
    git(source_tree, "init", "-q")
    git(source_tree, "add", ".")
    git(source_tree, "commit", "-qm", "release baseline")
    return source_tree, git(source_tree, "rev-parse", "HEAD")


@pytest.mark.parametrize("requested,expected", [("0.1.1", "0.1.1"), ("0.2.0", "0.2.0")])
def test_prepare_changes_only_the_five_version_files(candidate, monkeypatch, requested, expected):
    root, baseline = candidate
    run = subprocess.run
    locks = []

    def lock(command, *, cwd, **kwargs):
        if command[:2] != ["uv", "lock"]:
            return run(command, cwd=cwd, **kwargs)
        assert cwd != root and not cwd.is_relative_to(root)
        locks.append(cwd)
        lockfile = cwd / "uv.lock"
        assert f'version = "{expected}"' in lockfile.read_text()
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(pipeline.subprocess, "run", lock)
    sql = root / release.PACKAGE / "query.sql"
    sql.write_text("SELECT 3\n")
    with pytest.raises(ValueError, match="Commit the technical indicator"):
        pipeline.prepare(root, baseline, requested)
    git(root, "commit", "-qam", "update committed SQL")
    pipeline.prepare(root, baseline, requested)
    assert len(locks) == 2 and release.check_versions(root) == expected
    assert set(git(root, "diff", "--name-only").splitlines()) == set(map(str, pipeline.VERSION_FILES))
    git(root, "commit", "-qam", "prepare release")
    pipeline.prepare(root, baseline, requested)
    assert len(locks) == 2 and git(root, "status", "--porcelain") == ""


def test_failed_lock_never_changes_the_candidate(candidate, monkeypatch):
    root, baseline = candidate
    (root / release.PACKAGE / "query.sql").write_text("SELECT 4\n")
    git(root, "commit", "-qam", "change the package")
    run = subprocess.run

    def reject(command, **kwargs):
        if command[:2] == ["uv", "lock"]:
            raise subprocess.CalledProcessError(1, command)
        return run(command, **kwargs)

    monkeypatch.setattr(pipeline.subprocess, "run", reject)
    with pytest.raises(subprocess.CalledProcessError):
        pipeline.prepare(root, baseline, "0.1.1")
    assert release.check_versions(root) == "0.1.0"
    assert git(root, "status", "--porcelain") == ""


def test_build_uses_committed_files_and_reuses_verified_artifact(candidate, monkeypatch):
    root, baseline = candidate
    artifact = root / "fixture artifact"
    version = release.snapshot_version(root, "0.1.0")
    monkeypatch.setattr(pipeline, "builder_for", lambda _: pipeline.sys.executable)
    calls = []
    run = subprocess.run

    def build_wheel(command, **kwargs):
        if command[1:4] != ["-Im", "pip", "wheel"]:
            return run(command, **kwargs)
        calls.append(command)
        snapshot = Path(command[-1]) / "src" / release.MODULE
        wheel = Path(command[-2]) / pipeline.wheel_name(version)
        with ZipFile(wheel, "w") as contents:
            for name in ("query.sql", "__init__.py"):
                contents.write(snapshot / name, f"{release.MODULE}/{name}")
            contents.writestr(f"{release.MODULE}-{version}.dist-info/METADATA",
                              f"Name: {release.DISTRIBUTION}\nVersion: {version}\n")

    monkeypatch.setattr(pipeline.subprocess, "run", build_wheel)
    wheel = pipeline.build(root, baseline, artifact)
    assert pipeline.build(root, baseline, artifact) == wheel
    assert len(calls) == 1
    manifest_path = artifact / pipeline.MANIFEST
    manifest = json.loads(manifest_path.read_text())
    assert manifest["commit"] == baseline

    (root / "APP_ONLY").touch()
    git(root, "add", "APP_ONLY")
    git(root, "commit", "-qm", "unrelated App update")
    assert pipeline.verify(root, artifact) == wheel
    manifest_path.write_text(json.dumps({**manifest, "package_tree": "incorrect"}))
    with pytest.raises(ValueError, match="different committed technical indicator package"):
        pipeline.verify(root, artifact)
    manifest_path.write_text(json.dumps({**manifest, "commit": "0" * 40}))
    with pytest.raises(ValueError, match="commit .* is unavailable"):
        pipeline.verify(root, artifact)
    manifest_path.write_text(json.dumps(manifest))
    wheel.write_bytes(b"corrupt wheel")
    with pytest.raises(ValueError, match="SHA-256"):
        pipeline.build(root, baseline, artifact)
    assert len(calls) == 1

    with ZipFile(wheel, "w") as contents:
        contents.writestr(f"{release.MODULE}/__init__.py", "stale package")
        contents.writestr(f"{release.MODULE}/query.sql", "SELECT 2\n")
        contents.writestr(f"{release.MODULE}-{version}.dist-info/METADATA",
                          f"Name: {release.DISTRIBUTION}\nVersion: {version}\n")
    manifest_path.write_text(json.dumps({**manifest, "sha256": pipeline.wheel_digest(wheel)}))
    with pytest.raises(ValueError, match=r"differs from the candidate at __init__\.py"):
        pipeline.verify(root, artifact)


def test_snapshot_changes_for_checkout_source_and_leaves_version_files_intact(candidate):
    root, _ = candidate
    original = pipeline.selected_version(root, None)
    assert original.startswith("0.1.0+snapshot.g")
    (root / release.PACKAGE / "query.sql").write_text("SELECT 5\n")
    assert pipeline.selected_version(root, None) != original
    assert release.check_versions(root) == "0.1.0"
    assert pipeline.selected_version(root, "0.1.0") == "0.1.0"
    with pytest.raises(ValueError, match="must match"):
        pipeline.selected_version(root, "0.2.0")
    with pytest.raises(ValueError, match="Commit the technical indicator"):
        pipeline.clean_candidate(root)


def test_sync_reuses_matching_installed_snapshot(candidate, tmp_path, monkeypatch):
    root, _ = candidate
    expected = pipeline.selected_version(root, None)
    monkeypatch.setattr(pipeline.sys, "prefix", str(tmp_path))
    monkeypatch.setattr(pipeline.package, "check_installed",
                        lambda root, version, *, quiet: None if version == expected else pytest.fail(version))
    monkeypatch.setattr(pipeline, "builder_for", lambda root: pytest.fail("Rebuild for unchanged source"))
    assert pipeline.sync(root) == expected
