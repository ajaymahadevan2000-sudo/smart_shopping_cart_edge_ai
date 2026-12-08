"""Measure on-device inference speed for your README results table.

    python -m edge.benchmark --model yolov8n.pt --image sample.jpg --runs 100
"""
from __future__ import annotations

import argparse
import statistics
import time

from edge.detector import ObjectDetector


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark YOLO inference speed")
    parser.add_argument("--model", default="yolov8n.pt")
    parser.add_argument("--image", required=True, help="path to a test image")
    parser.add_argument("--runs", type=int, default=100)
    parser.add_argument("--warmup", type=int, default=5)
    args = parser.parse_args()

    import cv2

    frame = cv2.imread(args.image)
    if frame is None:
        raise SystemExit(f"Could not read image {args.image!r}")
    detector = ObjectDetector(args.model)
    for _ in range(args.warmup):
        detector.detect(frame)

    timings = []
    for _ in range(args.runs):
        start = time.perf_counter()
        detector.detect(frame)
        timings.append((time.perf_counter() - start) * 1000)

    mean_ms = statistics.mean(timings)
    print(f"Model: {args.model}   Runs: {args.runs}")
    print(f"Mean latency: {mean_ms:.1f} ms   Median: {statistics.median(timings):.1f} ms   "
          f"Max: {max(timings):.1f} ms   Throughput: {1000 / mean_ms:.1f} FPS")


if __name__ == "__main__":
    main()
