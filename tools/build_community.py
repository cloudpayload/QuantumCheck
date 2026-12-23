"""Build a Community release offline without importing the SDK.

Run with Python 3.11+ from the project folder. Use a new output directory.

  python3 tools/build_community.py --sdk QuantumCheck.pyz --out dist --sample Sample-Report.html

For a fresh build, --sdk also accepts a directory of packages installed from
tools/sdk-versions.txt. Only bytes matching the pinned SDK digest are accepted.
Omit --sample to ship a build without a pregenerated business example.
"""
import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import runpy
import stat
import tomllib
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SDK = runpy.run_path(str(ROOT / "quantumcheck/bundled.py"))
ROOT_FILES = (
    ".gitignore", "CHANGELOG.md", "CITATION.cff", "CONTRIBUTING.md", "LICENSE",
    "NOTICE", "README.md", "SECURITY.md", "START-HERE.txt", "pyproject.toml",
)
# Only shipped examples. Never pick up locally collected evidence or generated reports.
SAMPLES = (
    "AWS_Pilot.html", "AWS_Pilot.pdf", "QuantumCheck_Sample.html", "QuantumCheck_Sample.pdf",
    "research_comparison.md", "results.csv",
    *(name + ext for name in ("scheduled_uploads", "executive_report_hold", "executive_report_supported")
      for ext in (".md", ".html", ".pdf")),
)
SOURCE_PATTERNS = (
    ".github/ISSUE_TEMPLATE/*.md", ".github/workflows/*.yml", "docs/*.md", "docs/*.svg",
    "examples/*.py", "quantumcheck/*.py", "tests/*.py", "tools/*.py", "tools/sdk-versions.txt",
)
SDK_PACKAGES = {"boto3", "botocore", "jmespath", "dateutil", "s3transfer", "tzdata", "urllib3"}
APP_LAUNCHER = b"""import sys
if sys.version_info < (3, 11):
    sys.exit("QuantumCheck Community needs Python 3.11 or newer.")
from quantumcheck.cli import main
sys.exit(main())
"""


def regular_file(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Expected a regular file at {path}")
    return path.read_bytes()


def sdk_files(path):
    """Accept pinned SDK files from either a dedicated install or a built .pyz."""
    if path.is_symlink():
        raise ValueError("Supply an SDK location without symbolic links")
    if path.is_file():
        return SDK["read_sdk"](path)
    if not path.is_dir():
        raise ValueError("Supply a Community .pyz or an installed SDK directory")
    versions = regular_file(ROOT / "tools/sdk-versions.txt").decode("utf8").splitlines()
    metadata = {v.replace("-", "_").replace("==", "-") + ".dist-info" for v in versions}
    payload = {}
    for name in sorted(metadata | SDK_PACKAGES):
        folder = path / name
        if folder.is_symlink() or not folder.is_dir():
            raise ValueError(f"Missing SDK directory {name}")
        for p in folder.rglob("*"):
            if p.is_symlink():
                raise ValueError("SDK tree contains symbolic links")
            if p.is_dir() or "__pycache__" in p.parts or p.suffix in (".pyc", ".pyo"):
                continue
            # Omit interpreter- and installer-specific metadata.
            if name in metadata and p.name in {"RECORD", "INSTALLER", "REQUESTED", "direct_url.json"}:
                continue
            payload[p.relative_to(path).as_posix()] = regular_file(p)
    SDK["verify"](payload)
    return payload


def third_party_notices(payload):
    header = ("QuantumCheck Community includes the following Python packages in QuantumCheck.pyz.\n"
              "Their original license and notice files also appear in vendor/*dist-info/.\n\n")
    sections = [header.encode(), regular_file(ROOT / "tools/sdk-versions.txt")]
    for name, data in sorted(payload.items()):
        if ".dist-info/" in name and Path(name).stem.startswith(("AUTHORS", "LICENSE", "NOTICE")):
            sections.append(b"\n\n" + name.encode() + b"\n\n" + data)
    return b"".join(sections)


def source_files():
    names = set(ROOT_FILES)
    names.update(f"samples/{name}" for name in SAMPLES)
    for pattern in SOURCE_PATTERNS:
        names.update(p.relative_to(ROOT).as_posix() for p in ROOT.glob(pattern))
    if (ROOT / "quantumcheck/owner_check.html").exists():
        names.add("quantumcheck/owner_check.html")
    result = {}
    for name in sorted(names):
        p = ROOT
        for part in name.split("/"):
            p = p / part
            if p.is_symlink():
                raise ValueError(f"Refusing a symbolic link in {name}")
        result[name] = regular_file(p)
    return result


def archive(contents, prefix=""):
    """Fixed ordering, permissions, Unix origin, timestamps and compression."""
    stream = BytesIO()
    with zipfile.ZipFile(stream, "w") as z:
        for name, data in sorted(contents.items()):
            info = zipfile.ZipInfo(prefix + name, (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            if name.endswith(".pyz"):
                z.writestr(info, data, compress_type=zipfile.ZIP_STORED)
            else:
                z.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
    return stream.getvalue()


def checksums(files):
    return "".join(f"{sha256(data).hexdigest()}  {name}\n"
                   for name, data in sorted(files.items())).encode("utf8")


def build(sdk, sample, out):
    source = source_files()
    version = tomllib.loads(source["pyproject.toml"].decode())["project"]["version"]
    if not all(part.isdecimal() for part in version.split(".")):
        raise ValueError("Use a numeric release version")
    name = "QuantumCheck-Community-" + version
    payload = sdk_files(sdk)
    source["THIRD-PARTY-NOTICES.txt"] = third_party_notices(payload)
    runtime = {key: val for key, val in source.items()
               if key.startswith("quantumcheck/") or key in ("NOTICE", "LICENSE", "THIRD-PARTY-NOTICES.txt")}
    runtime["__main__.py"] = APP_LAUNCHER
    runtime.update({"vendor/" + name: data for name, data in payload.items()})
    source["QuantumCheck.pyz"] = archive(runtime)
    if "quantumcheck/owner_check.html" in source:
        source["Owner-Check.html"] = source["quantumcheck/owner_check.html"]
    if sample:
        example = regular_file(sample)
        if b"<html" not in example.lower() or b"fictional" not in example.lower():
            raise ValueError("Supply only a labeled fictional HTML sample")
        source["Sample-Report.html"] = example
    source["SHA256SUMS.txt"] = checksums(source)
    files = {"QuantumCheck.pyz": source["QuantumCheck.pyz"], name + ".zip": archive(source, name + "/")}
    out.mkdir(parents=True, exist_ok=True)
    if any((out / filename).exists() for filename in (*files, "SHA256SUMS.txt")):
        raise ValueError("Choose a fresh build destination")
    for filename, data in {**files, "SHA256SUMS.txt": checksums(files)}.items():
        with (out / filename).open("xb") as target:
            target.write(data)
    print(checksums(files).decode(), end="")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sdk", type=Path, required=True, help="Pinned local SDK install or Community .pyz")
    parser.add_argument("--sample", type=Path, help="Optional fictional HTML example")
    parser.add_argument("--out", type=Path, required=True, help="New output folder")
    options = parser.parse_args()
    try:
        build(options.sdk, options.sample, options.out)
    except (ValueError, OSError, zipfile.BadZipFile) as exc:
        parser.error(str(exc))
