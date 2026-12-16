# -*- coding: utf-8 -*-
"""
שרת זיהוי פנים ועיניים עבור ESP32-CAM
--------------------------------------
ה-ESP32 שולח תמונת JPEG בבקשת HTTP POST לכתובת /detect.
המחשב מפענח את התמונה, מזהה פנים ועיניים בעזרת OpenCV,
ומחזיר תשובת JSON קצרה, למשל:
    {"face": true, "faces": 1, "eyes": 2, "eyes_state": "open", "ms": 12}

eyes_state:
    "open"    - העיניים פתוחות
    "closed"  - העיניים סגורות
    "unknown" - לא זוהו פנים

בנוסף:
    http://<IP-של-המחשב>:5000/        -> דף צפייה חי בתמונה המעובדת
    http://<IP-של-המחשב>:5000/stream  -> זרם MJPEG של התמונה עם מסגרות
    http://<IP-של-המחשב>:5000/status  -> האם הנהג עייף (עבור לוח ההתראה)

הפעלה:
    pip install -r requirements.txt
    python server.py
"""

import logging
import threading
import time

import cv2
import numpy as np
from flask import Flask, Response, jsonify, request

# ---------------- הגדרות ----------------
HOST = "0.0.0.0"   # מאזין בכל כרטיסי הרשת של המחשב
PORT = 5000
SHOW_WINDOW = False  # True = פתיחת חלון OpenCV במחשב (דורש opencv-python ולא headless)
DETECT_EYES = True   # זיהוי עיניים פתוחות/סגורות

DROWSY_SECONDS = 3.0     # כמה שניות רצופות של עיניים סגורות מפעילות התראה
FACE_LOST_SECONDS = 1.0  # היעלמות פנים קצרה מזה לא מאפסת את הספירה
CAMERA_TIMEOUT = 2.0     # בלי תמונות במשך הזמן הזה = המצלמה מנותקת

# מודלים מובנים של OpenCV (Haar Cascade), מגיעים עם הספרייה
face_cascade = cv2.CascadeClassifier(
    cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
eye_cascade = cv2.CascadeClassifier(
    cv2.data.haarcascades + "haarcascade_eye_tree_eyeglasses.xml")

app = Flask(__name__)

# התמונה האחרונה (עם מסגרות) לצורך תצוגה
_last_jpeg = None
_last_lock = threading.Lock()


class DrowsinessTracker:
    """סופר כמה זמן העיניים סגורות ברצף ומחליט אם הנהג עייף."""

    def __init__(self):
        self._lock = threading.Lock()
        self._last_frame = None    # מתי הגיעה התמונה האחרונה
        self._closed_since = None  # מתי העיניים נסגרו (None = לא סגורות)
        self._last_face = None     # מתי נראו פנים לאחרונה
        self._eyes_state = "unknown"

    def update(self, eyes_state, now):
        """נקרא פעם אחת לכל תמונה שמגיעה מהמצלמה."""
        with self._lock:
            if self._last_frame is None or now - self._last_frame > CAMERA_TIMEOUT:
                self._closed_since = None  # היה נתק, מתחילים לספור מחדש
            self._last_frame = now
            self._eyes_state = eyes_state

            if eyes_state == "closed":
                self._last_face = now
                if self._closed_since is None:
                    self._closed_since = now
            elif eyes_state == "open":
                self._last_face = now
                self._closed_since = None
            elif (self._last_face is None
                  or now - self._last_face > FACE_LOST_SECONDS):
                self._closed_since = None

    def status(self, now):
        with self._lock:
            online = (self._last_frame is not None
                      and now - self._last_frame <= CAMERA_TIMEOUT)
            closed = 0.0
            if online and self._closed_since is not None:
                closed = self._last_frame - self._closed_since
            return {
                "drowsy": online and self._closed_since is not None
                          and closed >= DROWSY_SECONDS,
                "closed_seconds": round(closed, 1),
                "eyes_state": self._eyes_state if online else "unknown",
                "camera_online": online,
            }


tracker = DrowsinessTracker()


def analyze(frame):
    """מקבל תמונת BGR, מחזיר מילון תוצאות ותמונה מסומנת."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    gray = cv2.equalizeHist(gray)  # משפר זיהוי בתאורה חלשה (רכב)

    faces = face_cascade.detectMultiScale(
        gray, scaleFactor=1.1, minNeighbors=5, minSize=(60, 60))

    total_eyes = 0
    face_list = []
    for (x, y, w, h) in faces:
        cv2.rectangle(frame, (x, y), (x + w, y + h), (0, 255, 0), 2)
        eyes_in_face = 0
        if DETECT_EYES:
            # מחפשים עיניים רק בחצי העליון של הפנים - מהיר ומדויק יותר
            roi = gray[y:y + h // 2 + h // 10, x:x + w]
            eyes = eye_cascade.detectMultiScale(
                roi, scaleFactor=1.1, minNeighbors=6, minSize=(15, 15))
            for (ex, ey, ew, eh) in eyes[:2]:
                cv2.rectangle(frame, (x + ex, y + ey),
                              (x + ex + ew, y + ey + eh), (255, 0, 0), 2)
            eyes_in_face = min(len(eyes), 2)
            total_eyes += eyes_in_face
        face_list.append({"x": int(x), "y": int(y), "w": int(w), "h": int(h),
                          "eyes": eyes_in_face})

    # מצב העיניים. המזהה של OpenCV מוצא רק עין פתוחה, ולפעמים מפספס אחת,
    # ולכן מספיק לראות עין אחת כדי לקבוע שהעיניים פתוחות.
    if len(faces) == 0:
        eyes_state = "unknown"
    elif total_eyes > 0:
        eyes_state = "open"
    else:
        eyes_state = "closed"

    result = {
        "face": len(faces) > 0,
        "faces": int(len(faces)),
        "eyes": int(total_eyes),
        "eyes_state": eyes_state,
        "boxes": face_list,
    }
    return result, frame


@app.route("/detect", methods=["POST"])
def detect():
    t0 = time.time()
    data = request.get_data()
    if not data:
        return jsonify({"error": "empty body"}), 400

    frame = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        return jsonify({"error": "bad jpeg"}), 400

    result, marked = analyze(frame)
    result["ms"] = int((time.time() - t0) * 1000)

    now = time.monotonic()
    tracker.update(result["eyes_state"], now)
    status = tracker.status(now)
    result["drowsy"] = status["drowsy"]
    result["closed_seconds"] = status["closed_seconds"]

    if result["face"]:
        label = "FACE - EYES " + result["eyes_state"].upper()
        color = (0, 255, 0) if result["eyes_state"] == "open" else (0, 0, 255)
    else:
        label = "NO FACE"
        color = (0, 0, 255)
    cv2.putText(marked, label, (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2)

    if result["drowsy"]:
        cv2.putText(marked, "DROWSY!", (10, 60),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 255), 3)

    ok, jpg = cv2.imencode(".jpg", marked)
    if ok:
        global _last_jpeg
        with _last_lock:
            _last_jpeg = jpg.tobytes()

    if SHOW_WINDOW:
        cv2.imshow("ESP32 face detection", marked)
        cv2.waitKey(1)

    print(f"[{time.strftime('%H:%M:%S')}] {request.remote_addr}  "
          f"face={result['face']} eyes={result['eyes_state']} "
          f"closed={result['closed_seconds']}s {result['ms']}ms"
          f"{'  *** DROWSY ***' if result['drowsy'] else ''}")
    return jsonify(result)


@app.route("/status")
def status_route():
    """לוח ההתראה (מסך + MP3) שואל כאן כמה פעמים בשנייה אם הנהג עייף."""
    return jsonify(tracker.status(time.monotonic()))


@app.route("/stream")
def stream():
    def gen():
        while True:
            with _last_lock:
                jpg = _last_jpeg
            if jpg:
                yield (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n")
            time.sleep(0.1)
    return Response(gen(), mimetype="multipart/x-mixed-replace; boundary=frame")


@app.route("/")
def index():
    return ("<html><body style='background:#222;color:#eee;font-family:sans-serif'>"
            "<h2>ESP32 face detection</h2><img src='/stream' style='max-width:100%'>"
            "</body></html>")


if __name__ == "__main__":
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
    except OSError:
        ip = "127.0.0.1"
    print(f"Server running. Put this in the ESP32 sketch: http://{ip}:{PORT}/detect")
    print(f"Put this in the alert board sketch:         http://{ip}:{PORT}/status")
    print(f"Live view in browser:                       http://{ip}:{PORT}/")
    # בלי זה כל שאילתה של לוח ההתראה מדפיסה שורה ומציפה את המסך
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    app.run(host=HOST, port=PORT, threaded=True)
