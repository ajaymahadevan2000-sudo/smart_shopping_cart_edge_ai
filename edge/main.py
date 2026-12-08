"""Edge application: camera -> YOLO detection -> cart tracking -> MQTT/REST -> cloud.

Examples:
    python -m edge.main --simulate                 # no camera or model needed
    python -m edge.main --source 0 --show          # webcam with a live preview window
    python -m edge.main --source cart_video.mp4    # replay a recorded video
"""
from __future__ import annotations

import argparse
import logging
import sys
import threading
import time

from edge.config import EdgeConfig
from edge.detector import Detection, DetectorError, ObjectDetector, SimulatedDetector
from edge.model_updater import ModelUpdater
from edge.publisher import EventPublisher, MqttLink
from edge.session import CartSession

log = logging.getLogger("edge")

MAX_CONSECUTIVE_FAILURES = 10
BUFFER_FLUSH_SECONDS = 15.0


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Smart shopping cart edge application")
    parser.add_argument("--source", default="0", help="camera index, video file or stream URL (default 0)")
    parser.add_argument("--simulate", action="store_true", help="use simulated detections (no camera/model)")
    parser.add_argument("--fps", type=float, default=10.0, help="frame rate in --simulate mode (default 10)")
    parser.add_argument("--seed", type=int, default=None, help="random seed for --simulate")
    parser.add_argument("--show", action="store_true", help="show a preview window (q = quit, c = checkout)")
    parser.add_argument("--max-frames", type=int, default=None, help="stop after this many frames")
    parser.add_argument("--cart-id", default=None)
    parser.add_argument("--no-mqtt", action="store_true", help="use the REST API only")
    parser.add_argument("--log-level", default="INFO")
    return parser.parse_args(argv)


def open_capture(source: str):
    import cv2

    capture = cv2.VideoCapture(int(source) if source.isdigit() else source)
    if not capture.isOpened():
        raise RuntimeError(f"Could not open video source {source!r}")
    return capture


def draw_overlay(frame, detections: list[Detection], items: dict[str, int], behaviour: str):
    import cv2

    for d in detections:
        x1, y1, x2, y2 = (int(v) for v in d.bbox)
        cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 200, 0), 2)
        cv2.putText(frame, f"{d.label} {d.confidence:.2f}", (x1, max(15, y1 - 5)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 200, 0), 1)
    summary = ", ".join(f"{k} x{v}" for k, v in items.items()) or "cart empty"
    cv2.putText(frame, f"Cart: {summary}", (10, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2)
    cv2.putText(frame, f"Behaviour: {behaviour}", (10, 42), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2)
    return frame


def run(args: argparse.Namespace) -> int:
    config = EdgeConfig.from_env().with_overrides(
        cart_id=args.cart_id, mqtt_enabled=False if args.no_mqtt else None
    )
    log.info("Starting cart %s (simulate=%s, mqtt=%s)", config.cart_id, args.simulate, config.mqtt_enabled)

    link = None
    if config.mqtt_enabled:
        link = MqttLink(config.mqtt_host, config.mqtt_port, client_id=f"edge-{config.cart_id}")
        link.start()
    publisher = EventPublisher(config, link)
    session = CartSession(config, publisher)

    update_requested = threading.Event()
    publisher.subscribe_commands(
        lambda cmd: update_requested.set() if cmd.get("command") == "update_model" else None
    )

    updater = ModelUpdater(config)
    capture = None
    try:
        if args.simulate:
            detector = SimulatedDetector(seed=args.seed)
        else:
            updater.check_and_update()  # pick up a newer model from the cloud, if any
            detector = ObjectDetector(config.model_path, config.confidence)
            capture = open_capture(args.source)

        frames = 0
        failures = 0
        last_flush = time.monotonic()
        while args.max_frames is None or frames < args.max_frames:
            frame = None
            if capture is not None:
                ok, frame = capture.read()
                if not ok:
                    log.info("No more frames from %s", args.source)
                    break
            try:
                detections = detector.detect(frame)
                failures = 0
            except DetectorError as exc:
                failures += 1
                log.error("Detection failed (%d/%d): %s", failures, MAX_CONSECUTIVE_FAILURES, exc)
                if failures >= MAX_CONSECUTIVE_FAILURES:
                    log.error("Too many consecutive failures; stopping")
                    return 1
                continue

            for event in session.process(detections):
                log.info("%s: %s (now %d in cart)", event.type, event.item, event.quantity_in_cart)
            frames += 1

            if update_requested.is_set():
                update_requested.clear()
                if updater.check_and_update() and not args.simulate:
                    try:
                        detector.load()
                    except DetectorError as exc:
                        log.error("New model could not be loaded: %s", exc)

            if time.monotonic() - last_flush > BUFFER_FLUSH_SECONDS:
                publisher.flush_buffer()
                last_flush = time.monotonic()

            if args.show and frame is not None:
                import cv2

                cv2.imshow("Smart cart", draw_overlay(frame, detections, session.tracker.items, session.behaviour))
                key = cv2.waitKey(1) & 0xFF
                if key == ord("q"):
                    break
                if key == ord("c"):
                    log.info("Checkout: %s", session.checkout())
            if args.simulate:
                time.sleep(1.0 / max(args.fps, 0.1))
    except KeyboardInterrupt:
        log.info("Interrupted")
    except (DetectorError, RuntimeError) as exc:
        log.error("%s", exc)
        return 1
    finally:
        outcome = session.checkout()
        if outcome:
            log.info("Final checkout sent (%s)", outcome)
        publisher.flush_buffer()
        if capture is not None:
            capture.release()
        if args.show:
            import cv2

            cv2.destroyAllWindows()
        if link is not None:
            link.stop()
    return 0


def main(argv=None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )
    try:
        return run(args)
    except ValueError as exc:  # bad configuration
        log.error("Configuration error: %s", exc)
        return 2


if __name__ == "__main__":
    sys.exit(main())
