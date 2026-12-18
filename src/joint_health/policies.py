"""Download of the upstream policy set, pinned by version and file hash.

The policies come from the Hugging Face model repo ``pollen-robotics/microduck-policies``
at the tag that ``microduck`` pins (``[workspace.metadata.policies]`` in its
``Cargo.toml``, and ``scripts/seed-policies.sh``, which builds the same URL).
Their licence has not been checked, so they are fetched into the git-ignored
``cache/`` folder at setup and never committed or redistributed (PLAN.md
section 10).
"""

from __future__ import annotations

import hashlib
import os
import urllib.request
from pathlib import Path

POLICY_REPO = "pollen-robotics/microduck-policies"
#: the set microduck @ 73e7e31 pins
POLICY_VERSION = "v11"
#: sha256 of each file of the pinned set this project uses, first downloaded 2026-12-18
PINNED_SHA256 = {
    "velstand.onnx": "ce894d30b3343036d499bfac1102bdaa58d59a21c1b58401ecb70fb6a2f63e0a",
}
#: overrides the cache folder, which is ``cache/`` in this repository by default
CACHE_ENV = "JOINT_HEALTH_CACHE"
TIMEOUT_S = 60


def policy_url(file: str, version: str = POLICY_VERSION, repo: str = POLICY_REPO) -> str:
    """Hub URL of ``file`` at the tagged ``version`` of ``repo``."""
    return f"https://huggingface.co/{repo}/resolve/{version}/{file}"


def cache_dir() -> Path:
    configured = os.environ.get(CACHE_ENV)
    return Path(configured) if configured else Path(__file__).resolve().parents[2] / "cache"


def policy_path(file: str, version: str = POLICY_VERSION) -> Path:
    """Where ``file`` of the policy set ``version`` is kept once fetched."""
    return cache_dir() / "policies" / POLICY_REPO.split("/")[-1] / version / file


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _download(url: str, destination: Path) -> None:
    with urllib.request.urlopen(url, timeout=TIMEOUT_S) as response:
        destination.write_bytes(response.read())


def fetch(file: str = "velstand.onnx", version: str = POLICY_VERSION, sha256: str | None = None) -> Path:
    """Return the path of ``file``, downloading it first if it is missing or altered.

    The file must have the sha256 given, or the pinned one when none is given.
    A download with another hash is deleted and refused.
    """
    expected = sha256 or (PINNED_SHA256.get(file) if version == POLICY_VERSION else None)
    if expected is None:
        raise ValueError(f"no pinned sha256 for {file} of set {version}: pass one")
    path = policy_path(file, version)
    if path.is_file() and _sha256(path) == expected:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".part")
    try:
        _download(policy_url(file, version), partial)
        found = _sha256(partial)
        if found != expected:
            raise ValueError(f"{file} of set {version} has sha256 {found}, expected {expected}")
        partial.replace(path)
    finally:
        partial.unlink(missing_ok=True)
    return path


_sha256 = sha256  # fetch() has a parameter of the same name
