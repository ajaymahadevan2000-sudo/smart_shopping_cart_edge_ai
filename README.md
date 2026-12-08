# AI-Powered Smart Shopping Cart & Visual Market Basket Analysis

An edge-to-cloud IoT system. A camera on the cart detects the items placed in it (YOLO), a tracker turns the
detections into stable add/remove events, and the events stream to a cloud service over MQTT (with a REST
fallback). The cloud stores them, runs market basket analysis and shows the results on a live dashboard. New
model weights can be pushed back to the carts over the air.

**Tech:** Python, YOLO (Ultralytics), OpenCV, MQTT (paho-mqtt), REST (FastAPI), SQLite, pytest

```mermaid
flowchart LR
    A[Cart camera<br/>YOLO on-device] -->|MQTT / REST| B[Cloud<br/>FastAPI + SQLite]
    B --> C[Dashboard<br/>market basket insights]
    B -->|model updates| A
```

## Features

- Real-time object detection on a webcam, video file or stream (`edge/detector.py`)
- Debounced cart tracking: add/remove events only after an item is stable across frames (`edge/cart_tracker.py`)
- Shopper behaviour labels (idle, adding, removing, hesitating) with a pluggable classifier interface (`edge/behaviour.py`)
- MQTT publishing with REST fallback and an offline buffer so no events are lost (`edge/publisher.py`)
- Over-the-air model updates with SHA-256 verification (`edge/model_updater.py`, `cloud/publish_model.py`)
- REST API, MQTT ingest, SQLite storage with indexes, validation of every incoming message (`cloud/`)
- Market basket analysis (support, confidence, lift) and "customers also buy" recommendations (`cloud/analytics.py`)
- Live dashboard at `/`, a simulation mode that needs no camera, and an automated test suite with CI

Requires **Python 3.10 or newer**.

## Quick start (no camera, no broker)

```bash
git clone https://github.com/ajaymahadevan2000-sudo/smart_shopping_cart_edge_ai.git
cd smart_shopping_cart_edge_ai
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements-cloud.txt requests
```

**Terminal 1: cloud service** (REST only, so MQTT is switched off)

```bash
MQTT_ENABLED=0 uvicorn cloud.app:create_app --factory --port 8000
# Windows PowerShell:  $env:MQTT_ENABLED="0"; uvicorn cloud.app:create_app --factory --port 8000
# Windows cmd:         set MQTT_ENABLED=0 && uvicorn cloud.app:create_app --factory --port 8000
```

**Terminal 2: a simulated cart**

```bash
python -m edge.main --simulate --no-mqtt
```

Open <http://localhost:8000> to watch the dashboard fill up. Press `Ctrl+C` in terminal 2 to finish the
shopping trip; the basket is sent to the cloud as a checkout. Run it a few times (try `--cart-id cart-002`)
so the recommendations have several baskets to learn from.

## Run with MQTT

```bash
docker compose up -d                                  # starts a local Mosquitto broker
uvicorn cloud.app:create_app --factory --port 8000    # MQTT is on by default
python -m edge.main --simulate                        # events now travel over MQTT
```

## Run with a real camera and YOLO

```bash
pip install -r requirements-edge.txt
python -m edge.main --source 0 --show                 # webcam; q = quit, c = checkout
python -m edge.main --source cart_video.mp4           # or a recorded video
```

The default model `yolov8n.pt` is downloaded on first run (internet needed once). It recognises common COCO
classes such as apple, banana, orange, bottle and cup. To detect your own products, train a model with
`models/train.py` and publish it (see below).

## Tests

```bash
pip install -r requirements-dev.txt
pytest -q
```

The suite covers the tracker, behaviour rules, analytics maths, offline buffering and fallback logic, model
update checksums, API validation, and the MQTT message handler. The YOLO wrapper is tested against a stand-in
for the Ultralytics API, so the tests run anywhere without a GPU or a model download. CI runs them on every push.

## Over-the-air model updates

```bash
python -m cloud.publish_model runs/cart/train/weights/best.pt --version 1   # copy + checksum into model_store/
curl -X POST "http://localhost:8000/api/model/notify"                       # tell all carts to update now (needs MQTT)
```

Carts also check for a newer model at start-up. The download is verified against the SHA-256 in the manifest
before it replaces the live model.

## Configuration

Environment variables (see `.env.example`):

| Variable | Default | Used by | Meaning |
|---|---|---|---|
| `CART_ID` | `cart-001` | edge | Identifier sent with every event |
| `API_URL` | `http://localhost:8000` | edge | Cloud REST API |
| `MQTT_ENABLED` | `1` | both | Use MQTT (`0` = REST only) |
| `MQTT_HOST`, `MQTT_PORT` | `localhost`, `1883` | both | Broker address |
| `MODEL_PATH` | `yolov8n.pt` | edge | Weights file used (and replaced by model updates) |
| `CONFIDENCE` | `0.5` | edge | Minimum detection confidence |
| `STABLE_FRAMES` | `5` | edge | Frames a change must persist before it counts |
| `BUFFER_PATH` | `edge_buffer.jsonl` | edge | Offline buffer file |
| `DB_PATH` | `cloud_data.db` | cloud | SQLite file |
| `MODEL_STORE` | `model_store` | cloud | Folder holding published models |

## REST API

Interactive docs are served at <http://localhost:8000/docs>.

| Method and path | Purpose |
|---|---|
| `POST /api/events` | Store one cart event |
| `POST /api/checkout` | Store a finished basket |
| `GET /api/events?limit=` | Recent events |
| `GET /api/analytics/summary`, `/top-items`, `/behaviour` | Dashboard numbers |
| `GET /api/analytics/associations?min_support=&min_confidence=` | Association rules |
| `GET /api/recommendations?items=bread&items=milk` | Items to suggest for a cart |
| `GET /api/model/latest`, `GET /api/model/download/{filename}` | Model distribution |
| `POST /api/model/notify` | Tell carts to update their model |

MQTT topics are listed in [docs/architecture.md](docs/architecture.md).

## Project structure

```
edge/      camera loop, detector, tracker, behaviour, publisher, model updater, benchmark
cloud/     FastAPI app, MQTT ingest, SQLite layer, analytics, dashboard, model publisher
models/    training script (weights are not committed)
tests/     pytest suite
docs/      architecture notes
```

## Results

Measure these on your own hardware and dataset, then fill in the table:

```bash
python models/train.py --data your_items.yaml     # prints mAP@0.5 and mAP@0.5:0.95
python -m edge.benchmark --image sample.jpg       # prints latency and FPS on the cart device
```

| Metric | Value |
|---|---|
| Detection mAP@0.5 | [add your number] |
| Inference latency / FPS on the cart device | [add your number] |
| Behaviour classification accuracy | [add your number] |

## Demo

[Add a screenshot of the dashboard and a short GIF of the cart in action]

## Limitations and next steps

- The behaviour classifier is a rule-based baseline. A trained model can replace it by implementing the
  `BehaviourClassifier` interface in `edge/behaviour.py`.
- The API has no authentication and the broker allows anonymous access. Add both (and TLS) before exposing
  the system beyond your own machine.
- SQLite suits a single node. For many carts, move to PostgreSQL.
- Next: build the cart as a physical prototype with embedded hardware.

## License

MIT
