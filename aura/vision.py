"""Camera: is a person there, and is there a destination QR code?

Needs OpenCV and the NanoDet model (scripts/setup_vision.sh). Without them `available` is
False and nothing is reported: the robot still drives, it just cannot tell people from objects.
"""
import math
import os
import subprocess
import threading
import time

MODEL = os.path.expanduser("~/aura_models/object_detection_nanodet_2022nov.onnx")
PERSON_SCORE = 0.45
PERSON = 0
# things worth steering round (COCO labels): people, pets, bags, bottles, furniture and the like
OBSTACLE_LABELS = {0, 1, 13, 15, 16, 24, 25, 26, 28, 39, 56, 57, 58, 59, 60, 61, 62, 72, 75, 77}
QR_PREFIX = "AURA:DEST:"


def parse_code(text, destinations, patients):
    """'AURA:DEST:A+B:P001' -> (['A', 'B'], 'P001'), 'AURA:DEST:A' -> (['A'], None), else None.

    The code never holds patient details: the ID is looked up on the robot.
    """
    if not text or not text.startswith(QR_PREFIX):
        return None
    places, _, patient = text[len(QR_PREFIX):].partition(":")
    stops = places.split("+")
    if (len(stops) > 3 or any(stop not in destinations for stop in stops)
            or (patient and patient not in patients)):
        return None
    return stops, patient or None


def floor_positions(objects, camera_height_cm, horizon, size=(1280, 960), vertical_fov=67.0):
    """Where recognised things stand: [(degrees right of ahead, distance cm)].

    Uses the bottom edge of each box and how far it sits below level. Estimates only.
    horizon: where level is in the picture, 0 (top) to 1 (bottom).
    """
    width, height = size
    focal = (height / 2) / math.tan(math.radians(vertical_fov / 2))
    level = math.atan((horizon * height - height / 2) / focal)
    found = []
    for label, _, x1, _, x2, y2 in objects:
        if label not in OBSTACLE_LABELS or y2 > 0.985:      # bottom out of view: distance unknown
            continue
        below = math.atan((y2 * height - height / 2) / focal) - level
        if below <= math.radians(1.5):
            continue
        distance = camera_height_cm / math.tan(below)
        if not 20 <= distance <= 150:
            continue
        for x in (x1, (x1 + x2) / 2, x2):
            bearing = math.degrees(math.atan((x * width - width / 2) / focal))
            if abs(bearing) <= 40:
                found.append((bearing, distance))
    return found


def centre_square(image, side):
    height, width = image.shape[:2]
    side = min(side, height, width)
    top, left = (height - side) // 2, (width - side) // 2
    return image[top:top + side, left:left + side]


class Vision:
    def __init__(self, model=MODEL):
        self.available, self.reason, self.looks = False, "", 0
        try:
            import cv2
            import numpy
            self.cv2, self.np = cv2, numpy
            cv2.setNumThreads(2)            # leave half the Pi free: it runs hot
            self.net = cv2.dnn.readNet(model)
            self.qr = [cv2.QRCodeDetector()]
            if hasattr(cv2, "QRCodeDetectorAruco"):
                self.qr.insert(0, cv2.QRCodeDetectorAruco())    # better with tilted phones
            self.available = True
        except Exception as error:
            self.reason = f"{type(error).__name__}: {error}"

    def decode(self, jpeg):
        return self.cv2.imdecode(self.np.frombuffer(jpeg, self.np.uint8), self.cv2.IMREAD_COLOR)

    def objects(self, image, min_score=PERSON_SCORE):
        """[(label, score, x1, y1, x2, y2)] with positions as fractions of the picture."""
        np, cv2 = self.np, self.cv2
        size = 416
        frame = cv2.resize(image, (size, size)).astype(np.float32)
        frame = (frame - np.array([103.53, 116.28, 123.675], np.float32)) \
            / np.array([57.375, 57.12, 58.395], np.float32)
        self.net.setInput(cv2.dnn.blobFromImage(frame))
        scores, spreads = {}, {}
        for output in self.net.forward(self.net.getUnconnectedOutLayersNames()):
            columns = output.shape[-1]
            table = output.reshape(-1, columns)
            (scores if columns == 80 else spreads)[len(table)] = table
        boxes, found = [], []
        for count, table in scores.items():
            side = int(round(count ** 0.5))
            stride = size // side
            keep = np.where(table.max(axis=1) >= min_score)[0]
            for index in keep:
                label = int(table[index].argmax())
                spread = np.exp(spreads[count][index].reshape(4, -1))
                edges = (spread / spread.sum(axis=1, keepdims=True)) @ np.arange(spread.shape[1]) * stride
                cx = (index % side) * stride + (stride - 1) / 2
                cy = (index // side) * stride + (stride - 1) / 2
                x1, y1 = max(0.0, cx - edges[0]), max(0.0, cy - edges[1])
                x2, y2 = min(size, cx + edges[2]), min(size, cy + edges[3])
                boxes.append([float(x1), float(y1), float(x2 - x1), float(y2 - y1)])
                found.append((label, float(table[index, label]),
                              float(x1) / size, float(y1) / size, float(x2) / size, float(y2) / size))
        if not boxes:
            return []
        kept = cv2.dnn.NMSBoxes(boxes, [f[1] for f in found], min_score, 0.5)
        return [found[int(i)] for i in np.array(kept).reshape(-1)]

    def qr_text(self, image):
        """One search per picture, to keep the Pi cool. Mostly the middle at full detail (what
        the preview shows); now and then the other detector, or the whole picture."""
        self.looks += 1
        step = self.looks % 4
        if step == 3:
            view = self.cv2.resize(image, (640, image.shape[0] * 640 // image.shape[1]))
        else:
            view = centre_square(image, image.shape[0] * 5 // 8)
        detector = self.qr[1 if step == 1 and len(self.qr) > 1 else 0]
        return detector.detectAndDecode(view)[0] or None

    def preview(self, jpeg, size=240):
        """The middle of the camera picture, mirrored like a selfie, sized for the screen."""
        cv2 = self.cv2
        gray = cv2.imdecode(self.np.frombuffer(jpeg, self.np.uint8), cv2.IMREAD_REDUCED_GRAYSCALE_2)
        view = cv2.flip(cv2.resize(centre_square(gray, gray.shape[0] * 5 // 8), (size, size)), 1)
        return cv2.imencode(".jpg", cv2.cvtColor(view, cv2.COLOR_GRAY2BGR),
                            [cv2.IMWRITE_JPEG_QUALITY, 55])[1].tobytes()


STREAM = ["rpicam-vid", "-n", "-t", "0", "--codec", "mjpeg", "--width", "1280", "--height", "960",
          "--framerate", "5", "--autofocus-mode", "continuous", "--flush", "-o", "-"]


def last_frame(buffer):
    """(newest complete JPEG or None, bytes still being received)."""
    end = buffer.rfind(b"\xff\xd9")
    if end < 0:
        return None, buffer
    start = buffer.rfind(b"\xff\xd8", 0, end)
    return (buffer[start:end + 2] if start >= 0 else None), buffer[end + 2:]


class Camera:
    """Keeps the camera running and holds the newest frame. Restarts it if it stops."""

    def __init__(self, command=STREAM, retry_s=3.0):
        self.command, self.retry_s = command, retry_s
        self._frame, self._at = None, -1e9
        self._process, self._closed = None, threading.Event()
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while not self._closed.is_set():
            try:
                self._process = subprocess.Popen(self.command, stdout=subprocess.PIPE,
                                                 stderr=subprocess.DEVNULL)
                buffer = b""
                while chunk := self._process.stdout.read1(65536):
                    frame, buffer = last_frame(buffer + chunk)
                    buffer = buffer[-2_000_000:]
                    if frame:
                        self._frame, self._at = frame, time.monotonic()
                self._process.wait()
            except OSError as error:
                print("camera:", error, flush=True)
            self._closed.wait(self.retry_s)

    def latest(self, max_age_s=1.5):
        """The newest JPEG, or None if the camera has gone quiet."""
        return self._frame if time.monotonic() - self._at <= max_age_s else None

    def close(self):
        self._closed.set()
        if self._process and self._process.poll() is None:
            self._process.terminate()
