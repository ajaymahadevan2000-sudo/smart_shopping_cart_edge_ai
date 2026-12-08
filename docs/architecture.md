# Architecture

```mermaid
flowchart LR
    subgraph Cart["Cart (edge)"]
        CAM[Camera] --> DET[YOLO detector]
        DET --> TRK[Cart tracker<br/>debounce add/remove]
        TRK --> BEH[Behaviour classifier]
        TRK --> PUB[Event publisher]
        BEH --> PUB
        UPD[Model updater]
    end
    subgraph Cloud["Cloud"]
        ING[MQTT ingest]
        API[FastAPI REST API]
        DB[(SQLite)]
        ANA[Market basket analytics]
        DASH[Dashboard]
        STORE[Model store]
    end
    PUB -- "MQTT cart/ID/events" --> ING
    PUB -- "REST fallback /api/events, /api/checkout" --> API
    ING --> DB
    API --> DB
    DB --> ANA --> DASH
    API -- "MQTT cart/ID/commands: update_model" --> UPD
    UPD -- "REST /api/model/latest + download (SHA-256 verified)" --> STORE
```

## Design decisions

- **Debouncing (`edge/cart_tracker.py`)**: a change in an item's count is only accepted after it is seen on
  several consecutive frames, so missed detections do not create phantom add/remove events.
- **Delivery order (`edge/publisher.py`)**: MQTT first (low overhead, good for a stream of small events), REST
  as fallback, and a local JSONL buffer when neither works. The buffer is re-sent in order when the cloud is back.
  A permanent rejection (HTTP 4xx) is dropped instead of retried forever.
- **Model updates**: the cloud publishes a manifest (version, filename, SHA-256). The cart downloads to a temp
  file, verifies the checksum and only then replaces the live model, so a corrupt download never breaks detection.
- **Analytics (`cloud/analytics.py`)**: pairwise association rules with support, confidence and lift; the
  recommendations endpoint turns them into "customers with X also buy Y" suggestions.
- **Storage (`cloud/db.py`)**: SQLite with indexes on the columns the queries filter and group by.

## MQTT topics

| Topic | Direction | Payload |
|---|---|---|
| `cart/<cart_id>/events` | cart to cloud | item_added / item_removed / behaviour event (JSON) |
| `cart/<cart_id>/commands` | cloud to cart | `{"command": "update_model"}` |
| `cart/all/commands` | cloud to all carts | same |
