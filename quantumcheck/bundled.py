"""Load the Community build's optional, pinned Python SDK for a live check.

The SDK looks up service models and the TLS trust store by filename.  Materialize
only its verified, pure-Python files in a private temporary directory.  A source
install without an adjacent portable build uses the ordinary installed SDK.
"""
import hashlib
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import zipfile
import zipimport
import zlib

# Sorted records of the exact seven reviewed SDK packages. See tools/build_community.py.
SDK_SHA256 = "1513d8d317e6dfd1adc7dcd6cc112339e05691cd52f0a99c9054752a45be3d1b"
SDK_FILES = 2904
SDK_BYTES = 24_841_608
_PREFIX = "vendor/"
_runtime = None


def verify(files):
    """Bind every payload byte to its relative path before writing any files."""
    if len(files) != SDK_FILES or sum(map(len, files.values())) != SDK_BYTES:
        raise ValueError("Unexpected SDK size")
    result = hashlib.sha256()
    for name, data in sorted(files.items()):
        parts = name.split("/")
        if len(parts) < 2 or any(not re.fullmatch(r"[A-Za-z0-9_+-][A-Za-z0-9_.+-]*", s)
                                 for s in parts):
            raise ValueError("Unexpected SDK path")
        line = f"{hashlib.sha256(data).hexdigest()} {len(data)} {name}\n"
        result.update(line.encode("ascii"))
    if result.hexdigest() != SDK_SHA256:
        raise ValueError("The SDK does not match the pinned community distribution")


def read_sdk(path):
    """Verify the complete embedded SDK in memory, with bounded decompression."""
    files = {}
    remaining = SDK_BYTES
    with zipfile.ZipFile(path) as package:
        for info in package.infolist():
            if not info.filename.startswith(_PREFIX):
                continue
            name = info.filename[len(_PREFIX):]
            mode = stat.S_IFMT(info.external_attr >> 16)
            if (len(files) >= SDK_FILES or name in files or info.file_size > remaining
                    or mode not in (0, stat.S_IFREG) or info.orig_filename != info.filename):
                raise ValueError("Unexpected SDK member")
            data = package.read(info)
            if len(data) != info.file_size:
                raise ValueError("Incomplete SDK member")
            files[name] = data
            remaining -= len(data)
    verify(files)
    return files


def _bundle():
    if isinstance(__loader__, zipimport.zipimporter):
        return Path(__loader__.archive)
    # Never discover archives from PATH, the process working directory or a URL.
    local = Path(__file__).resolve().parents[1] / "QuantumCheck.pyz"
    return local if local.exists() else None


def enable_sdk():
    """Prepare imports before the first live AWS call. No downloads or credentials."""
    global _runtime
    if _runtime is not None:
        return
    archive = _bundle()
    if archive is None:
        return
    if sys.version_info < (3, 11):
        raise RuntimeError("The bundled AWS review needs Python 3.11 or newer.")
    tmp = None
    try:
        if archive.is_symlink() or not archive.is_file():
            raise ValueError("Use a regular package file")
        files = read_sdk(archive)
        tmp = tempfile.TemporaryDirectory(prefix="quantumcheck-community-")
        for name, data in files.items():
            path = Path(tmp.name, *name.split("/"))
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as f:
                f.write(data)
    except (OSError, ValueError, RuntimeError, EOFError, zipfile.BadZipFile, zlib.error):
        if tmp is not None:
            tmp.cleanup()
        raise RuntimeError("Could not load the bundled AWS SDK. Use a fresh Community download "
                           "and check for available temporary disk space.") from None
    # Keep the private directory alive for the process, including SDK lazy loads.
    # TemporaryDirectory removes it at normal interpreter exit.
    _runtime = tmp
    sys.path.insert(0, os.path.abspath(tmp.name))
