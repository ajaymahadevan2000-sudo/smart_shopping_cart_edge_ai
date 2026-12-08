"""Fine-tune a YOLO model on your own product images and print the metrics for your README.

    python models/train.py --data path/to/items.yaml --epochs 50

`items.yaml` follows the standard Ultralytics dataset format (train/val image folders + class names).
Afterwards publish the weights to the carts with:
    python -m cloud.publish_model runs/cart/train/weights/best.pt --version 1
"""
from __future__ import annotations

import argparse
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Train a YOLO model for cart item detection")
    parser.add_argument("--data", required=True, help="dataset YAML file")
    parser.add_argument("--base", default="yolov8n.pt", help="pretrained weights to start from")
    parser.add_argument("--epochs", type=int, default=50)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--project", default="runs/cart")
    args = parser.parse_args()

    if not Path(args.data).is_file():
        raise SystemExit(f"Dataset file not found: {args.data}")
    try:
        from ultralytics import YOLO
    except ImportError:
        raise SystemExit("ultralytics is not installed. Run: pip install -r requirements-edge.txt")

    model = YOLO(args.base)
    model.train(data=args.data, epochs=args.epochs, imgsz=args.imgsz, project=args.project, name="train")
    metrics = model.val()

    best = Path(model.trainer.save_dir) / "weights" / "best.pt"
    print("\n=== Results for your README ===")
    print(f"mAP@0.5      : {metrics.box.map50:.3f}")
    print(f"mAP@0.5:0.95 : {metrics.box.map:.3f}")
    print(f"Best weights : {best}")


if __name__ == "__main__":
    main()
