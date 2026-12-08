"""Cloud service: REST API + MQTT ingest + analytics + dashboard.

    uvicorn cloud.app:create_app --factory --reload
"""
from __future__ import annotations

import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse

from cloud.analytics import association_rules, recommend
from cloud.config import CloudConfig
from cloud.db import Database
from cloud.mqtt_ingest import MqttIngest
from cloud.schemas import CheckoutIn, EventIn

log = logging.getLogger(__name__)
STATIC_DIR = Path(__file__).parent / "static"


def read_manifest(store: Path) -> Optional[dict]:
    path = store / "manifest.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {"version": str(data["version"]), "filename": str(data["filename"]), "sha256": str(data["sha256"])}
    except (OSError, ValueError, KeyError):
        return None


def create_app(config: Optional[CloudConfig] = None) -> FastAPI:
    config = config or CloudConfig.from_env()
    db = Database(config.db_path)
    db.init()
    store_dir = Path(config.model_store)

    def store_event(event: EventIn) -> None:
        db.add_event(
            event.cart_id, event.ts.isoformat(), event.type,
            item=event.item, quantity=event.quantity_in_cart,
            confidence=event.confidence, behaviour=event.behaviour,
        )

    ingest = MqttIngest(config.mqtt_host, config.mqtt_port, store_event) if config.mqtt_enabled else None

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if ingest is not None:
            ingest.start()
        yield
        if ingest is not None:
            ingest.stop()

    app = FastAPI(title="Smart Cart Cloud", version="1.0.0", lifespan=lifespan)
    app.state.ingest = ingest
    app.state.db = db

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "mqtt_connected": bool(ingest and ingest.connected)}

    # ---------------------------------------------------------------- ingest
    @app.post("/api/events", status_code=201)
    def post_event(event: EventIn) -> dict:
        store_event(event)
        return {"status": "stored"}

    @app.post("/api/checkout", status_code=201)
    def post_checkout(checkout: CheckoutIn) -> dict:
        basket_id = db.add_checkout(
            checkout.cart_id, checkout.started_at.isoformat(), checkout.ended_at.isoformat(), checkout.items
        )
        return {"basket_id": basket_id}

    # ---------------------------------------------------------------- reads / analytics
    @app.get("/api/events")
    def list_events(limit: int = Query(50, ge=1, le=500)) -> list[dict]:
        return db.recent_events(limit)

    @app.get("/api/analytics/summary")
    def summary() -> dict:
        return db.summary()

    @app.get("/api/analytics/top-items")
    def top_items(limit: int = Query(10, ge=1, le=100)) -> list[dict]:
        return db.top_items(limit)

    @app.get("/api/analytics/behaviour")
    def behaviour() -> list[dict]:
        return db.behaviour_counts()

    @app.get("/api/analytics/associations")
    def associations(
        min_support: float = Query(0.1, gt=0, le=1),
        min_confidence: float = Query(0.3, ge=0, le=1),
    ) -> list[dict]:
        return association_rules(db.basket_sets(), min_support, min_confidence)

    @app.get("/api/recommendations")
    def recommendations(
        items: list[str] = Query(..., description="items currently in the cart"),
        limit: int = Query(3, ge=1, le=20),
        min_support: float = Query(0.05, gt=0, le=1),
    ) -> list[dict]:
        rules = association_rules(db.basket_sets(), min_support, 0.2)
        return recommend(rules, items, limit)

    # ---------------------------------------------------------------- model distribution
    @app.get("/api/model/latest")
    def model_latest() -> dict:
        manifest = read_manifest(store_dir)
        if manifest is None:
            raise HTTPException(status_code=404, detail="No model has been published")
        return manifest

    @app.get("/api/model/download/{filename}")
    def model_download(filename: str):
        manifest = read_manifest(store_dir)
        if manifest is None or filename != manifest["filename"]:
            raise HTTPException(status_code=404, detail="Unknown model file")
        path = (store_dir / filename).resolve()
        if store_dir.resolve() not in path.parents or not path.is_file():
            raise HTTPException(status_code=404, detail="Model file missing")
        return FileResponse(path, media_type="application/octet-stream", filename=filename)

    @app.post("/api/model/notify")
    def model_notify(cart_id: str = Query("all", min_length=1, max_length=64)) -> dict:
        """Tell one cart (or all carts) to check for a new model now."""
        if ingest is None:
            raise HTTPException(status_code=503, detail="MQTT is disabled; carts will pick the model up on restart")
        published = ingest.publish_command(cart_id, {"command": "update_model"})
        if not published:
            raise HTTPException(status_code=503, detail="MQTT broker not connected")
        return {"published": True, "cart_id": cart_id}

    # ---------------------------------------------------------------- dashboard
    @app.get("/", include_in_schema=False)
    def dashboard() -> FileResponse:
        return FileResponse(STATIC_DIR / "dashboard.html")

    return app
