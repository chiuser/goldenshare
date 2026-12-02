"""Prepare formal versions and build, verify or install an offline indicator wheel."""

import argparse
from email.parser import BytesParser
import fcntl
from hashlib import file_digest
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

# The deployment interpreter invokes this script with -I.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_technical_indicator_package as package


PACKAGE_CONFIG = package.PROJECT / "pyproject.toml"
VERSION_FILES = (PACKAGE_CONFIG, *(directory / filename for directory in package.CONSUMERS
                                  for filename in ("pyproject.toml", "uv.lock")))
MANIFEST = "manifest.json"


def git(root, *arguments):
    return subprocess.check_output(["git", *arguments], cwd=root, text=True).strip()


def clean_candidate(root):
    if git(root, "status", "--porcelain", "--untracked-files=all", "--",
           str(package.PROJECT), *map(str, VERSION_FILES[1:])):
        raise ValueError("Commit the technical indicator package and release metadata before preparing or building")
    commit = package.git_commit(root, "HEAD")
    tree = git(root, "rev-parse", f"{commit}:{package.PROJECT.as_posix()}")
    return commit, tree


def baseline_commit(root, baseline, candidate):
    base = package.git_commit(root, baseline)
    if subprocess.run(["git", "merge-base", "--is-ancestor", base, candidate], cwd=root).returncode:
        raise ValueError("The previous release must be an ancestor of the candidate")
    return base


def export_commit(root, commit, target, paths):
    archive = target.parent / "source.tar"
    subprocess.run(["git", "archive", f"--output={archive}", commit, "--", *map(str, paths)], cwd=root, check=True)
    with tarfile.open(archive) as exported:
        exported.extractall(target, filter="data")


def version_parts(version):
    if not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", version):
        raise ValueError(f"Expected a three-part release version, got {version!r}")
    return tuple(map(int, version.split(".")))


def replace_version(path, pattern, version):
    modified, count = re.subn(pattern, lambda match: f"{match[1]}{version}{match[2]}", path.read_text(), flags=re.M)
    if count != 1:
        raise ValueError(f"Expected a single technical indicator version in {path}")
    path.write_text(modified)


def prepare(root, baseline, requested):
    candidate, _ = clean_candidate(root)
    baseline = baseline_commit(root, baseline, candidate)
    current = package.check_versions(root)
    previous, _ = package.compare_releases(root, baseline)
    if requested == current and version_parts(current) > version_parts(previous):
        print(f"Reusing committed candidate version {current}")
        return
    if version_parts(requested) <= max(version_parts(previous), version_parts(current)):
        raise ValueError(f"New version must advance beyond {previous} and {current}")

    with TemporaryDirectory(prefix="goldenshare-indicator-versions-") as temporary:
        snapshot = Path(temporary) / "source"
        export_commit(root, candidate, snapshot, (package.PROJECT, *VERSION_FILES[1:]))
        replace_version(snapshot / PACKAGE_CONFIG, r'^(version\s*=\s*")[^"\n]+(")$', requested)
        for consumer in package.CONSUMERS:
            replace_version(snapshot / consumer / "pyproject.toml",
                            rf'(\"{package.DISTRIBUTION}==)[^\";]+([;\"])', requested)
            lock = snapshot / consumer / "uv.lock"
            replace_version(lock, rf'^(name = "{package.DISTRIBUTION}"\nversion = ")[^"\n]+(")$', requested)
            command = ["uv", "lock", "--no-python-downloads"]
            verified = subprocess.run([*command, "--check", "--offline", "--no-cache"], cwd=lock.parent)
            if verified.returncode:
                subprocess.run(command, cwd=lock.parent, check=True)
        package.check_versions(snapshot)
        if clean_candidate(root)[0] != candidate:
            raise ValueError("Candidate changed while preparing release metadata")
        originals = {path: (root / path).read_bytes() for path in VERSION_FILES}
        try:
            for path in VERSION_FILES:
                (root / path).write_bytes((snapshot / path).read_bytes())
        except BaseException:
            for path, previous_content in originals.items():
                (root / path).write_bytes(previous_content)
            raise
    print(f"Prepared {requested} from {candidate}. Review and commit the release metadata before building.")


def wheel_digest(wheel):
    with wheel.open("rb") as content:
        return file_digest(content, "sha256").hexdigest()


def wheel_name(version):
    return f"{package.MODULE}-{version}-py3-none-any.whl"


def check_wheel(source, wheel, version):
    prefix = f"{package.MODULE}/"
    dist_info = f"{package.MODULE}-{version}.dist-info/"
    with ZipFile(wheel) as contents:
        names = [name for name in contents.namelist() if not name.endswith("/")]
        if len(names) != len(set(names)) or contents.testzip() is not None:
            raise ValueError("Wheel has duplicate or damaged files")
        metadata = BytesParser().parsebytes(contents.read(f"{dist_info}METADATA"))
        if metadata["Name"] != package.DISTRIBUTION or metadata["Version"] != version:
            raise ValueError("Wheel metadata does not match the expected distribution and version")
        rows = {f"{prefix}{file.as_posix()}": file for file in package.package_files(source)}
        if {name for name in names if not name.startswith(dist_info)} != set(rows):
            raise ValueError("Wheel package files do not match the candidate Python and SQL files")
        for name, path in rows.items():
            if contents.read(name) != (source / path).read_bytes():
                raise ValueError(f"Wheel differs from the candidate at {path}")


def selected_version(root, requested):
    release = package.check_versions(root)
    version_parts(release)
    if requested is None:
        return package.snapshot_version(root, release)
    if requested != release:
        raise ValueError(f"Formal version {requested} must match the committed project version {release}")
    return release


def builder_for(root):
    configured = os.environ.get("INDICATOR_BUILD_PYTHON")
    candidates = (configured,) if configured else (
        sys.executable, str(Path(sys.base_prefix) / "bin/python3"),
    )
    requirements = package.read_toml(root / PACKAGE_CONFIG)["build-system"]["requires"]
    build_dependencies = [re.match(r"[A-Za-z0-9_.-]+", requirement)[0] for requirement in requirements]
    probe = "import sys; from importlib.metadata import version; [version(name) for name in sys.argv[1:]]"
    for candidate in dict.fromkeys(candidates):
        executable = shutil.which(candidate)
        if executable and subprocess.run([executable, "-Ic", probe, "pip", *build_dependencies],
                                         capture_output=True).returncode == 0:
            return executable
    raise ValueError(f"Offline build requires pip and {', '.join(requirements)} in an existing Python. "
                     "Set INDICATOR_BUILD_PYTHON to that interpreter.")


def copy_checkout(root, snapshot):
    paths = (PACKAGE_CONFIG, *(package.PACKAGE / path for path in package.package_files(root / package.PACKAGE)))
    for path in paths:
        target = snapshot / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / path, target)


def build_wheel(snapshot, output, version, builder, epoch):
    replace_version(snapshot / PACKAGE_CONFIG, r'^(version\s*=\s*")[^"\n]+(")$', version)
    subprocess.run([builder, "-Im", "pip", "wheel", "--no-index", "--no-cache-dir", "--no-deps",
                    "--no-build-isolation", "--check-build-dependencies", "--wheel-dir", str(output),
                    str(snapshot / package.PROJECT)],
                   env={**os.environ, "SOURCE_DATE_EPOCH": epoch}, stdout=sys.stderr, check=True)
    wheel = output / wheel_name(version)
    check_wheel(snapshot / package.PACKAGE, wheel, version)
    return wheel


def sync(root, *, committed=False, requested=None):
    with (Path(sys.prefix) / ".technical-indicator-install.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        candidate = clean_candidate(root)[0] if committed or requested is not None else None
        version = selected_version(root, requested)
        try:
            package.check_installed(root, version, quiet=True)
            return version
        except (ValueError, package.metadata.PackageNotFoundError):
            if requested is not None:
                package.check_before_install(root, version)

        initial = version if requested is None else package.snapshot_version(root, version)
        builder = builder_for(root)
        with TemporaryDirectory(prefix="goldenshare-indicator-install-") as temporary:
            directory = Path(temporary)
            snapshot = directory / "source"
            if candidate:
                export_commit(root, candidate, snapshot, (package.PROJECT,))
            else:
                copy_checkout(root, snapshot)
            release = package.read_toml(snapshot / PACKAGE_CONFIG)["project"]["version"]
            if package.snapshot_version(snapshot, release) != initial:
                raise ValueError("The technical indicator source changed while copying the build input. Run again.")
            wheel = build_wheel(snapshot, directory, version, builder, "315532800")
            if package.snapshot_version(root, release) != initial or (candidate and clean_candidate(root)[0] != candidate):
                raise ValueError("The technical indicator source changed while building. Run again.")
            subprocess.run([builder, "-Im", "pip", "--python", sys.executable, "install", "--no-index",
                            "--no-cache-dir", "--no-deps", "--force-reinstall", str(wheel)],
                           stdout=sys.stderr, check=True)
        package.check_installed(root, version, quiet=True)
        return version


def verify(root, artifact, requested=None):
    _, tree = clean_candidate(root)
    version = selected_version(root, requested)
    manifest = json.loads((artifact / MANIFEST).read_text())
    name = wheel_name(version)
    if manifest["version"] != version or manifest["wheel"] != name:
        raise ValueError(f"Expected an artifact for technical indicator version {version}")
    if manifest["package_tree"] != tree:
        raise ValueError("Wheel was built for a different committed technical indicator package")
    if not re.fullmatch(r"[0-9a-f]{40}", manifest["commit"]):
        raise ValueError("Artifact manifest must record the full build commit")
    commit = manifest["commit"]
    try:
        built_tree = git(root, "rev-parse", "--verify", f"{commit}:{package.PROJECT.as_posix()}")
    except subprocess.CalledProcessError as error:
        raise ValueError(f"Artifact build commit {commit} is unavailable in this checkout") from error
    if built_tree != tree:
        raise ValueError(f"Artifact build commit {commit} does not match the committed package")
    wheel = artifact / name
    if wheel_digest(wheel) != manifest["sha256"]:
        raise ValueError("Wheel SHA-256 differs from the release manifest")
    check_wheel(root / package.PACKAGE, wheel, version)
    return wheel.resolve()


def build(root, baseline, artifact, requested=None):
    candidate, tree = clean_candidate(root)
    version = selected_version(root, requested)
    if requested is not None:
        previous, _ = package.compare_releases(root, baseline_commit(root, baseline, candidate))
        if version_parts(version) <= version_parts(previous):
            raise ValueError(f"Formal version must advance beyond {previous}")
    if artifact.exists():
        return verify(root, artifact, requested)
    artifact.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=artifact.parent, prefix=".indicator-build-") as temporary:
        temporary = Path(temporary)
        snapshot = temporary / "source"
        bundle = temporary / "bundle"
        bundle.mkdir()
        export_commit(root, candidate, snapshot, (package.PROJECT,))
        epoch = git(root, "log", "-1", "--format=%ct", candidate, "--", str(package.PROJECT))
        wheel = build_wheel(snapshot, bundle, version, builder_for(root), epoch)
        (bundle / MANIFEST).write_text(json.dumps({
            "version": version, "commit": candidate, "package_tree": tree,
            "wheel": wheel.name, "sha256": wheel_digest(wheel),
        }, indent=2, sort_keys=True) + "\n")
        if clean_candidate(root)[0] != candidate:
            raise ValueError("Candidate changed while building the wheel")
        try:
            bundle.rename(artifact)
        except OSError:
            if not artifact.is_dir():
                raise
            return verify(root, artifact, requested)
    return artifact / wheel_name(version)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    preparation = commands.add_parser("prepare")
    preparation.add_argument("--base-ref", required=True)
    preparation.add_argument("--version", required=True)
    build_command = commands.add_parser("build")
    build_command.add_argument("--base-ref")
    build_command.add_argument("--version")
    build_command.add_argument("artifact", type=Path)
    verification = commands.add_parser("verify")
    verification.add_argument("--version")
    verification.add_argument("artifact", type=Path)
    installation = commands.add_parser("sync")
    installation.add_argument("--committed", action="store_true")
    installation.add_argument("--version")
    installation.add_argument("--install-app", action="store_true")
    args = parser.parse_args()
    root = package.ROOT
    try:
        if args.command == "prepare":
            prepare(root, args.base_ref, args.version)
        elif args.command == "build":
            if bool(args.base_ref) != bool(args.version):
                raise ValueError("Formal builds require both --version and --base-ref")
            print(build(root, args.base_ref, args.artifact.resolve(), args.version))
        elif args.command == "verify":
            print(verify(root, args.artifact.resolve(), args.version))
        else:
            version = sync(root, committed=args.committed, requested=args.version)
            if args.install_app:
                subprocess.run([builder_for(root), "-Im", "pip", "--python", sys.executable, "install", "-e", "."],
                               cwd=root, stdout=sys.stderr, check=True)
            print(version)
    except (OSError, ValueError, TypeError, KeyError, BadZipFile, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
