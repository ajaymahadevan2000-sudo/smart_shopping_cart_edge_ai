"""Over-the-air model updates: download new weights from the cloud API and verify them."""
from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import quote

from edge.config import EdgeConfig

log = logging.getLogger(__name__)


class ModelUpdater:
    def __init__(self, config: EdgeConfig, http_get: Optional[Callable[..., Any]] = None) -> None:
        self.config = config
        self._http_get = http_get
        self.version_file = Path(config.model_path + ".version")

    def _get(self, url: str, **kwargs):
        get = self._http_get
        if get is None:
            import requests

            get = requests.get
        return get(url, **kwargs)

    def current_version(self) -> Optional[str]:
        try:
            return self.version_file.read_text(encoding="utf-8").strip() or None
        except FileNotFoundError:
            return None

    def check_and_update(self) -> Optional[str]:
        """Download and install the latest model if newer. Returns the new version, else None."""
        base = self.config.api_url.rstrip("/")
        try:
            response = self._get(f"{base}/api/model/latest", timeout=5)
        except Exception as exc:
            log.warning("Model check failed: %s", exc)
            return None
        if response.status_code == 404:
            log.info("No model published in the cloud yet")
            return None
        if response.status_code != 200:
            log.warning("Model check returned HTTP %s", response.status_code)
            return None

        try:
            manifest = response.json()
            version = str(manifest["version"])
            filename = str(manifest["filename"])
            expected_sha = str(manifest["sha256"]).lower()
        except (ValueError, KeyError) as exc:
            log.warning("Malformed model manifest: %s", exc)
            return None

        if version == self.current_version():
            log.info("Model is up to date (version %s)", version)
            return None

        tmp_path = self.config.model_path + ".download"
        digest = hashlib.sha256()
        try:
            download = self._get(
                f"{base}/api/model/download/{quote(filename)}", timeout=60, stream=True
            )
            if download.status_code != 200:
                log.warning("Model download returned HTTP %s", download.status_code)
                return None
            parent = os.path.dirname(self.config.model_path)
            if parent:
                os.makedirs(parent, exist_ok=True)
            with open(tmp_path, "wb") as fh:
                for chunk in download.iter_content(chunk_size=65536):
                    digest.update(chunk)
                    fh.write(chunk)
        except Exception as exc:
            log.warning("Model download failed: %s", exc)
            self._remove(tmp_path)
            return None

        if digest.hexdigest() != expected_sha:
            log.error("Downloaded model failed its checksum; keeping the current model")
            self._remove(tmp_path)
            return None

        os.replace(tmp_path, self.config.model_path)
        self.version_file.write_text(version, encoding="utf-8")
        log.info("Installed model version %s", version)
        return version

    @staticmethod
    def _remove(path: str) -> None:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
