# Models

Weights are not committed to git (they are large). Options:

- **Quick start:** the default `yolov8n.pt` (COCO) is downloaded automatically by Ultralytics on first run.
  It already recognises everyday items such as apple, banana, orange, bottle and cup.
- **Your own items:** train with `python models/train.py --data your_items.yaml`, then publish the result
  to the carts with `python -m cloud.publish_model path/to/best.pt --version 1`.
