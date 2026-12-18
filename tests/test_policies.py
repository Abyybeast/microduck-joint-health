"""Download of the pinned upstream policy set (no network: the download is faked)."""

import hashlib

import pytest

from joint_health import policies


@pytest.fixture
def cache(tmp_path, monkeypatch):
    monkeypatch.setenv(policies.CACHE_ENV, str(tmp_path))
    return tmp_path


def _serve(monkeypatch, payload: bytes):
    """Fake the Hub: every download writes ``payload``. Returns the list of URLs asked for."""
    asked = []

    def download(url, destination):
        asked.append(url)
        destination.write_bytes(payload)

    monkeypatch.setattr(policies, "_download", download)
    return asked


def _sha(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def test_url_points_at_the_tagged_revision_of_the_policy_repo():
    assert policies.policy_url("velstand.onnx", version="v11") == (
        "https://huggingface.co/pollen-robotics/microduck-policies/resolve/v11/velstand.onnx"
    )


def test_pinned_set_is_v11_with_a_hash_for_velstand():
    # [workspace.metadata.policies] in microduck Cargo.toml @ 73e7e31
    assert policies.POLICY_VERSION == "v11"
    assert len(policies.PINNED_SHA256["velstand.onnx"]) == 64


def test_policy_lives_in_the_cache_under_its_version(cache):
    assert policies.policy_path("velstand.onnx", version="v11") == (
        cache / "policies" / "microduck-policies" / "v11" / "velstand.onnx"
    )


def test_fetch_downloads_a_missing_file_and_checks_its_hash(cache, monkeypatch):
    asked = _serve(monkeypatch, b"graph")

    path = policies.fetch("velstand.onnx", version="v11", sha256=_sha(b"graph"))

    assert path == policies.policy_path("velstand.onnx", version="v11")
    assert path.read_bytes() == b"graph"
    assert asked == [policies.policy_url("velstand.onnx", version="v11")]


def test_fetch_refuses_a_download_with_the_wrong_hash_and_keeps_nothing(cache, monkeypatch):
    _serve(monkeypatch, b"truncated")

    with pytest.raises(ValueError, match="sha256"):
        policies.fetch("velstand.onnx", version="v11", sha256=_sha(b"graph"))

    folder = policies.policy_path("velstand.onnx", version="v11").parent
    assert not folder.exists() or list(folder.iterdir()) == []


def test_fetch_reuses_a_cached_file_with_the_right_hash(cache, monkeypatch):
    asked = _serve(monkeypatch, b"graph")
    first = policies.fetch("velstand.onnx", version="v11", sha256=_sha(b"graph"))

    again = policies.fetch("velstand.onnx", version="v11", sha256=_sha(b"graph"))

    assert again == first
    assert len(asked) == 1


def test_fetch_replaces_a_cached_file_whose_hash_is_wrong(cache, monkeypatch):
    stale = policies.policy_path("velstand.onnx", version="v11")
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b"old")
    asked = _serve(monkeypatch, b"graph")

    path = policies.fetch("velstand.onnx", version="v11", sha256=_sha(b"graph"))

    assert path.read_bytes() == b"graph"
    assert len(asked) == 1


def test_fetch_uses_the_pinned_hash_by_default(cache, monkeypatch):
    _serve(monkeypatch, b"not the pinned velstand")

    with pytest.raises(ValueError, match="sha256"):
        policies.fetch("velstand.onnx")


def test_fetch_refuses_a_file_with_no_known_hash(cache, monkeypatch):
    _serve(monkeypatch, b"anything")

    with pytest.raises(ValueError, match="no pinned sha256"):
        policies.fetch("roulade.onnx")
