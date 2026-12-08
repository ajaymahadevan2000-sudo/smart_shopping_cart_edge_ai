import hashlib

from edge.config import EdgeConfig
from edge.model_updater import ModelUpdater

WEIGHTS = b"fake-model-weights" * 100
SHA = hashlib.sha256(WEIGHTS).hexdigest()


class Resp:
    def __init__(self, status=200, body=None, content=b""):
        self.status_code = status
        self._body = body
        self._content = content

    def json(self):
        return self._body

    def iter_content(self, chunk_size=1):
        for i in range(0, len(self._content), chunk_size):
            yield self._content[i:i + chunk_size]


def make_get(manifest, content=WEIGHTS, manifest_status=200):
    def get(url, **kwargs):
        if url.endswith("/api/model/latest"):
            return Resp(manifest_status, manifest)
        return Resp(200, content=content)
    return get


def updater(tmp_path, get):
    config = EdgeConfig(model_path=str(tmp_path / "models" / "best.pt"), api_url="http://cloud:8000")
    return ModelUpdater(config, http_get=get), config


def test_installs_new_model_and_records_version(tmp_path):
    up, config = updater(tmp_path, make_get({"version": "2", "filename": "best.pt", "sha256": SHA}))
    assert up.check_and_update() == "2"
    assert (tmp_path / "models" / "best.pt").read_bytes() == WEIGHTS
    assert up.current_version() == "2"
    assert up.check_and_update() is None          # already up to date


def test_rejects_checksum_mismatch(tmp_path):
    up, config = updater(tmp_path, make_get({"version": "2", "filename": "best.pt", "sha256": "0" * 64}))
    assert up.check_and_update() is None
    assert not (tmp_path / "models" / "best.pt").exists()
    assert not (tmp_path / "models" / "best.pt.download").exists()


def test_no_model_published(tmp_path):
    up, _ = updater(tmp_path, make_get(None, manifest_status=404))
    assert up.check_and_update() is None


def test_cloud_unreachable(tmp_path):
    def get(url, **kwargs):
        raise ConnectionError("down")
    up, _ = updater(tmp_path, get)
    assert up.check_and_update() is None


def test_malformed_manifest(tmp_path):
    up, _ = updater(tmp_path, make_get({"version": "2"}))
    assert up.check_and_update() is None
