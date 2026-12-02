"""Check the technical indicator release and the package an interpreter loads."""

import argparse
import subprocess
import sysconfig
import tomllib
from importlib import metadata, util
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECT = Path("packages/technical_indicators")
MODULE = "goldenshare_technical_indicators"
DISTRIBUTION = "goldenshare-technical-indicators"
PACKAGE = PROJECT / "src" / MODULE
CONSUMERS = (Path("."), Path("lake_console/orchestrator"))


def read_toml(path):
    with path.open("rb") as file:
        return tomllib.load(file)


def check_versions(root):
    release = read_toml(root / PROJECT / "pyproject.toml")["project"]["version"]
    for consumer in CONSUMERS:
        dependencies = read_toml(root / consumer / "pyproject.toml")["project"]["dependencies"]
        pin = f"{DISTRIBUTION}=={release}"
        if pin not in [dependency.partition(";")[0].strip() for dependency in dependencies]:
            raise ValueError(f"{consumer / 'pyproject.toml'} must pin {pin}")
        lock = read_toml(root / consumer / "uv.lock")
        versions = [package["version"] for package in lock["package"] if package["name"] == DISTRIBUTION]
        if versions != [release]:
            raise ValueError(f"{consumer / 'uv.lock'} must resolve {pin}")
    return release


def git_commit(root, revision):
    return subprocess.check_output(
        ["git", "rev-parse", "--verify", "--end-of-options", f"{revision}^{{commit}}"],
        cwd=root, text=True,
    ).strip()


def compare_releases(root, baseline):
    commit = git_commit(root, baseline)
    version_file = PROJECT / "pyproject.toml"
    previous = tomllib.loads(subprocess.check_output(
        ["git", "show", f"{commit}:{version_file.as_posix()}"], cwd=root, text=True,
    ))["project"]["version"]
    changed = subprocess.run(
        ["git", "diff", "--quiet", commit, "HEAD", "--", str(PACKAGE), str(version_file)],
        cwd=root, check=False,
    )
    if changed.returncode not in (0, 1):
        raise ValueError("Could not compare the technical indicator package against the baseline")
    return previous, changed.returncode == 1


def check_version_bump(root, baseline, release):
    previous, changed = compare_releases(root, baseline)
    if changed and tuple(map(int, release.split("."))) <= tuple(map(int, previous.split("."))):
        raise ValueError(f"Technical indicator release changed and must advance beyond {previous}")


def package_files(path):
    return {file.relative_to(path) for file in path.rglob("*") if file.is_file() and file.suffix in {".py", ".sql"}}


def snapshot_version(root, release):
    paths = [PROJECT / "pyproject.toml", *(PACKAGE / file for file in sorted(package_files(root / PACKAGE)))]
    digest = sha256()
    for path in paths:
        digest.update(path.as_posix().encode() + b"\0")
        digest.update(sha256((root / path).read_bytes()).digest())
    return f"{release}+snapshot.g{digest.hexdigest()}"


def check_installed(root, release, *, require_installation_directory=True, quiet=False):
    installed = metadata.version(DISTRIBUTION)
    if installed != release:
        raise ValueError(f"Expected {DISTRIBUTION} {release}, found {installed}")
    spec = util.find_spec(MODULE)
    if spec is None or spec.origin is None or not Path(spec.origin).is_file():
        raise ValueError(f"Could not locate the files imported for {MODULE}")
    origin = Path(spec.origin).resolve()
    source, target = root / PACKAGE, origin.parent
    if require_installation_directory:
        installation_dirs = {Path(sysconfig.get_path(kind)).resolve() for kind in ("purelib", "platlib")}
        if not any(origin.is_relative_to(path) for path in installation_dirs):
            raise ValueError(f"Expected an installed wheel in this interpreter, found {origin}")
    expected, actual = package_files(source), package_files(target)
    different = expected ^ actual
    different.update(file for file in expected & actual if (source / file).read_bytes() != (target / file).read_bytes())
    if different:
        raise ValueError(f"Technical indicator files differ at {target}: {', '.join(map(str, sorted(different)))}")
    if not quiet:
        print(f"{DISTRIBUTION} {installed} verified at {origin}")


def check_before_install(root, release):
    try:
        installed = metadata.version(DISTRIBUTION)
    except metadata.PackageNotFoundError:
        return
    if installed == release:
        check_installed(root, release, require_installation_directory=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-ref", help="Previous committed revision for the release version check")
    installation = parser.add_mutually_exclusive_group()
    installation.add_argument("--before-install", action="store_true", help="Prevent replacing a release with different files")
    installation.add_argument("--installed", action="store_true", help="Verify the package imported by this interpreter")
    parser.add_argument("--expected-version", help="Exact version selected by the sync step")
    args = parser.parse_args()
    try:
        release = check_versions(ROOT)
        if args.base_ref:
            check_version_bump(ROOT, args.base_ref, release)
        if args.before_install:
            check_before_install(ROOT, release)
        if args.installed:
            allowed = (release, snapshot_version(ROOT, release))
            installed = args.expected_version or metadata.version(DISTRIBUTION)
            if installed not in allowed:
                raise ValueError(f"Expected {DISTRIBUTION} {release} or its current snapshot, found {installed}")
            check_installed(ROOT, installed)
    except (OSError, ValueError, metadata.PackageNotFoundError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
