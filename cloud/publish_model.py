"""Publish new model weights so carts can download them.

    python -m cloud.publish_model path/to/best.pt --version 2
    curl -X POST http://localhost:8000/api/model/notify      # tell carts to update now
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
from pathlib import Path


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def publish(model_file: str, version: str, store_dir: str = "model_store") -> dict:
    source = Path(model_file)
    if not source.is_file():
        raise FileNotFoundError(f"Model file not found: {model_file}")
    store = Path(store_dir)
    store.mkdir(parents=True, exist_ok=True)
    destination = store / source.name
    shutil.copy2(source, destination)

    manifest = {"version": str(version), "filename": source.name, "sha256": sha256_of(destination)}
    tmp = store / "manifest.json.tmp"
    tmp.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    os.replace(tmp, store / "manifest.json")
    return manifest


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Publish a model for the carts to download")
    parser.add_argument("model_file")
    parser.add_argument("--version", required=True)
    parser.add_argument("--store", default=os.environ.get("MODEL_STORE", "model_store"))
    args = parser.parse_args(argv)
    manifest = publish(args.model_file, args.version, args.store)
    print(f"Published {manifest['filename']} as version {manifest['version']} (sha256 {manifest['sha256'][:12]}...)")


if __name__ == "__main__":
    main()
