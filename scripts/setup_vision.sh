#!/bin/sh
# Run once ON THE PI (needs internet): camera recognition of people and QR codes.
set -e
. ~/pawvigate-env/bin/activate
python -c "import cv2" 2>/dev/null || pip install --no-cache-dir opencv-python-headless
mkdir -p ~/aura_models
curl -fL -o ~/aura_models/object_detection_nanodet_2022nov.onnx \
  https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/object_detection_nanodet/object_detection_nanodet_2022nov.onnx
python -c "import cv2, os; cv2.dnn.readNet(os.path.expanduser('~/aura_models/object_detection_nanodet_2022nov.onnx')); print('vision ready', cv2.__version__)"
