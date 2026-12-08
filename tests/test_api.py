import hashlib

import pytest
from fastapi.testclient import TestClient

from cloud.app import create_app
from cloud.config import CloudConfig
from cloud.publish_model import publish


@pytest.fixture
def client(tmp_path):
    config = CloudConfig(db_path=str(tmp_path / "test.db"), model_store=str(tmp_path / "store"), mqtt_enabled=False)
    with TestClient(create_app(config)) as c:
        c.store = tmp_path / "store"
        yield c


def event(**overrides):
    base = {"cart_id": "cart-001", "ts": "2026-01-01T10:00:00+00:00", "type": "item_added",
            "item": "milk", "quantity_in_cart": 1, "confidence": 0.9}
    base.update(overrides)
    return base


def checkout(items, cart="cart-001"):
    return {"cart_id": cart, "started_at": "2026-01-01T10:00:00+00:00",
            "ended_at": "2026-01-01T10:10:00+00:00", "items": items}


def test_health(client):
    assert client.get("/health").json() == {"status": "ok", "mqtt_connected": False}


def test_event_roundtrip(client):
    assert client.post("/api/events", json=event()).status_code == 201
    rows = client.get("/api/events").json()
    assert rows[0]["item"] == "milk" and rows[0]["cart_id"] == "cart-001"


@pytest.mark.parametrize("payload", [
    event(item=None),                          # item required
    event(type="exploded"),                    # unknown type
    event(confidence=1.5),                     # out of range
    event(ts="not-a-date"),
    {"type": "behaviour", "cart_id": "c", "ts": "2026-01-01T10:00:00Z"},   # behaviour required
])
def test_invalid_events_rejected(client, payload):
    assert client.post("/api/events", json=payload).status_code == 422


def test_behaviour_event_and_counts(client):
    body = {"cart_id": "c1", "ts": "2026-01-01T10:00:00Z", "type": "behaviour", "behaviour": "adding"}
    client.post("/api/events", json=body)
    client.post("/api/events", json=body)
    assert client.get("/api/analytics/behaviour").json() == [{"behaviour": "adding", "count": 2}]


@pytest.mark.parametrize("payload", [
    checkout({}),
    checkout({"milk": 0}),
    {**checkout({"milk": 1}), "ended_at": "2025-01-01T10:00:00+00:00"},
])
def test_invalid_checkouts_rejected(client, payload):
    assert client.post("/api/checkout", json=payload).status_code == 422


def test_analytics_pipeline(client):
    for items in ({"bread": 1, "butter": 1}, {"bread": 2, "butter": 1, "milk": 1},
                  {"bread": 1, "butter": 1}, {"milk": 1}, {"milk": 1, "eggs": 1}):
        assert client.post("/api/checkout", json=checkout(items)).status_code == 201

    assert client.get("/api/analytics/summary").json()["baskets"] == 5
    top = client.get("/api/analytics/top-items?limit=2").json()
    assert top[0] == {"item": "bread", "total_quantity": 4, "baskets": 3}

    rules = client.get("/api/analytics/associations?min_support=0.2&min_confidence=0.5").json()
    bread_rule = next(r for r in rules if r["antecedent"] == "bread" and r["consequent"] == "butter")
    assert bread_rule["lift"] > 1

    recs = client.get("/api/recommendations", params={"items": ["bread"], "min_support": 0.2}).json()
    assert recs[0]["item"] == "butter"


def test_query_parameter_validation(client):
    assert client.get("/api/events?limit=0").status_code == 422
    assert client.get("/api/analytics/associations?min_support=0").status_code == 422


def test_model_distribution(client, tmp_path):
    assert client.get("/api/model/latest").status_code == 404

    weights = tmp_path / "best.pt"
    weights.write_bytes(b"weights" * 50)
    publish(str(weights), "3", str(client.store))

    manifest = client.get("/api/model/latest").json()
    assert manifest["version"] == "3" and manifest["filename"] == "best.pt"
    download = client.get("/api/model/download/best.pt")
    assert download.status_code == 200
    assert hashlib.sha256(download.content).hexdigest() == manifest["sha256"]

    assert client.get("/api/model/download/other.pt").status_code == 404
    assert client.get("/api/model/download/..%2Fsecret").status_code == 404


def test_notify_requires_mqtt(client):
    assert client.post("/api/model/notify").status_code == 503


def test_dashboard_is_served(client):
    response = client.get("/")
    assert response.status_code == 200 and "Smart Cart Dashboard" in response.text
