# -*- coding: utf-8 -*-
"""
שרת זיהוי עייפות בנהיגה
-----------------------
ה-ESP32-CAM שולח תמונות JPEG אל /detect, וכל העיבוד נעשה כאן במחשב (MediaPipe).
לוח ההתראה (מסך + MP3) שואל את /status אם הנהג עייף.

התראה: עיניים סגורות וגם פה לא פתוח גדול, ברצף, במשך DROWSY_SECONDS.
ההתראה נפסקת כשהעיניים נפתחות.

    http://localhost:5000/   דף צפייה חי

הפעלה: לחיצה כפולה על start_server.bat
"""
import logging
import socket
import threading
import time
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
from flask import Flask, Response, jsonify, request
from mediapipe.tasks.python import BaseOptions, vision

# ---------------- הגדרות ----------------
HOST = "0.0.0.0"
PORT = 5000

DROWSY_SECONDS = 3.0          # כמה שניות רצופות מפעילות התראה
EYE_CLOSED_BELOW = 0.15       # פתיחת עין קטנה מזה = סגורה (הערך החי מוצג בדף)
MOUTH_WIDE_ABOVE = 0.5        # פתיחת פה גדולה מזה = פה פתוח גדול

FLICKER_SECONDS = 0.3         # טעות זיהוי קצרה מזה לא מאפסת את הספירה
FACE_LOST_SECONDS = 1.0       # היעלמות פנים קצרה מזה לא מאפסת את הספירה
ALARM_FACE_LOST_SECONDS = 5.0 # בזמן התראה: הראש נפל מהתמונה? ממשיכים להתריע
CAMERA_TIMEOUT = 2.0          # בלי תמונות במשך הזמן הזה = המצלמה מנותקת

# נקודות ב-MediaPipe Face Mesh: פינה, 2 למעלה, פינה, 2 למטה
RIGHT_EYE = (33, 160, 158, 133, 153, 144)
LEFT_EYE = (362, 385, 387, 263, 373, 380)
LIP_TOP, LIP_BOTTOM, LIP_LEFT, LIP_RIGHT = 13, 14, 78, 308


class Span:
    """משך רצוף של מצב, עם סבלנות להפסקות קצרות."""

    def __init__(self):
        self.start = self.last_true = None

    def update(self, active, now, grace):
        if active:
            if self.start is None:
                self.start = now
            self.last_true = now
        elif self.start is not None and now - self.last_true > grace:
            self.start = None

    @property
    def seconds(self):
        return 0.0 if self.start is None else self.last_true - self.start


class DrowsinessTracker:
    def __init__(self):
        self._lock = threading.Lock()
        self._last_frame = None
        self._last_closure = 0.0
        self._reset()

    def _reset(self):
        self._eyes = Span()      # עיניים סגורות
        self._mouth = Span()     # פה פתוח גדול
        self._fatigue = Span()   # עיניים סגורות + פה לא פתוח גדול
        self._drowsy = False
        self._eyes_state = self._mouth_state = "unknown"

    def update(self, eyes_state, mouth_state, now):
        with self._lock:
            if self._last_frame is not None and now - self._last_frame > CAMERA_TIMEOUT:
                self._reset()
            self._last_frame = now
            self._eyes_state, self._mouth_state = eyes_state, mouth_state

            if eyes_state == "unknown":
                grace = ALARM_FACE_LOST_SECONDS if self._drowsy else FACE_LOST_SECONDS
            else:
                grace = FLICKER_SECONDS
            closed, wide = eyes_state == "closed", mouth_state == "wide"
            before = self._eyes.seconds
            self._eyes.update(closed, now, grace)
            if before and self._eyes.start is None:
                self._last_closure = before
            self._mouth.update(wide, now, grace)
            self._fatigue.update(closed and not wide, now, grace)

            if self._fatigue.seconds >= DROWSY_SECONDS:
                self._drowsy = True
            if self._eyes.start is None:
                self._drowsy = False

    def status(self, now):
        with self._lock:
            online = (self._last_frame is not None
                      and now - self._last_frame <= CAMERA_TIMEOUT)
            return {
                "drowsy": online and self._drowsy,
                "closed_seconds": round(self._eyes.seconds, 1) if online else 0.0,
                "last_closure_seconds": round(self._last_closure, 1),
                "mouth_wide_seconds": round(self._mouth.seconds, 1) if online else 0.0,
                "eyes_state": self._eyes_state if online else "unknown",
                "mouth_state": self._mouth_state if online else "unknown",
                "camera_online": online,
            }


class FaceAnalyzer:
    def __init__(self):
        # טוענים מהזיכרון, כדי שנתיב עם עברית לא יפריע ל-MediaPipe
        model = (Path(__file__).parent / "face_landmarker.task").read_bytes()
        self._landmarker = vision.FaceLandmarker.create_from_options(
            vision.FaceLandmarkerOptions(
                base_options=BaseOptions(model_asset_buffer=model), num_faces=1))
        self._lock = threading.Lock()  # המודל לא תומך בקריאות במקביל

    def analyze(self, frame):
        """מחזיר תוצאות ומסמן את העיניים והפה על התמונה."""
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        with self._lock:
            found = self._landmarker.detect(
                mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)).face_landmarks
        if not found:
            return {"face": False, "eyes_state": "unknown", "mouth_state": "unknown",
                    "eye_open": None, "mouth_open": None}

        h, w = frame.shape[:2]
        pts = np.array([(p.x * w, p.y * h) for p in found[0]])

        def dist(a, b):
            return float(np.linalg.norm(pts[a] - pts[b]))

        def eye_ratio(e):
            return ((dist(e[1], e[5]) + dist(e[2], e[4]))
                    / max(2 * dist(e[0], e[3]), 1e-6))

        eye = (eye_ratio(RIGHT_EYE) + eye_ratio(LEFT_EYE)) / 2
        mouth = dist(LIP_TOP, LIP_BOTTOM) / max(dist(LIP_LEFT, LIP_RIGHT), 1e-6)
        closed, wide = eye < EYE_CLOSED_BELOW, mouth > MOUTH_WIDE_ABOVE

        for idx, bad in ((RIGHT_EYE, closed), (LEFT_EYE, closed),
                         ((LIP_LEFT, LIP_TOP, LIP_RIGHT, LIP_BOTTOM), wide)):
            cv2.polylines(frame, [pts[list(idx)].astype(np.int32)], True,
                          (0, 0, 255) if bad else (0, 255, 0), 1)
        return {"face": True,
                "eyes_state": "closed" if closed else "open",
                "mouth_state": "wide" if wide else "closed",
                "eye_open": round(eye, 3), "mouth_open": round(mouth, 3)}


app = Flask(__name__)
tracker = DrowsinessTracker()
analyzer = FaceAnalyzer()
_lock = threading.Lock()
_last_jpeg = None
_last_result = {}


@app.route("/detect", methods=["POST"])
def detect():
    global _last_jpeg, _last_result
    t0 = time.monotonic()
    data = request.get_data()
    frame = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR) if data else None
    if frame is None:
        return jsonify({"error": "bad jpeg"}), 400

    result = analyzer.analyze(frame)
    now = time.monotonic()
    tracker.update(result["eyes_state"], result["mouth_state"], now)
    status = tracker.status(now)
    result.update(drowsy=status["drowsy"], closed_seconds=status["closed_seconds"],
                  ms=int((now - t0) * 1000))

    ok, jpg = cv2.imencode(".jpg", frame)
    with _lock:
        if result["drowsy"] and not _last_result.get("drowsy"):
            print(f"[{time.strftime('%H:%M:%S')}] *** DROWSY ***", flush=True)
        if ok:
            _last_jpeg = jpg.tobytes()
        _last_result = result
    return jsonify(result)


@app.route("/status")
def status_route():
    status = tracker.status(time.monotonic())
    with _lock:
        if status["camera_online"]:
            status.update({k: _last_result.get(k) for k in ("eye_open", "mouth_open", "ms")})
    return jsonify(status)


@app.route("/stream")
def stream():
    def gen():
        sent = None
        while True:
            with _lock:
                jpg = _last_jpeg
            if jpg is not None and jpg is not sent:
                sent = jpg
                yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n"
            time.sleep(0.03)
    return Response(gen(), mimetype="multipart/x-mixed-replace; boundary=frame")


PAGE = """<!doctype html><html lang="he" dir="rtl"><meta charset="utf-8">
<title>זיהוי עייפות בנהיגה</title><style>
body{background:#16191d;color:#eee;font:18px system-ui;margin:0;padding:24px;text-align:center}
img{width:min(640px,100%);min-height:240px;background:#000;border-radius:8px}
#msg{font-size:32px;font-weight:700;padding:14px;margin:0 auto 16px;max-width:612px;border-radius:8px;background:#1f5c3a}
#msg.off{background:#444}#msg.bad{background:#b3261e}
table{margin:16px auto;border-spacing:24px 6px;text-align:right}td:last-child{font-weight:700}
</style><div id="msg" class="off">מתחבר...</div><img src="/stream" alt="וידאו מהמצלמה">
<table><tr><td>עיניים<td id="eyes"><tr><td>עיניים סגורות ברצף<td id="closed">
<tr><td>עצימה אחרונה<td id="last"><tr><td>פה<td id="mouth"><tr><td>מדד עין / פה<td id="raw" dir="ltr"></table>
<script>
const $=i=>document.getElementById(i),E={open:'פתוחות',closed:'סגורות',unknown:'לא זוהו פנים'},
M={wide:'פתוח גדול',closed:'לא פתוח גדול',unknown:'-'};
async function tick(){let t='השרת לא פועל',c='off';try{
const s=await(await fetch('/status')).json();
if(!s.camera_online)t='המצלמה לא מחוברת';
else if(s.drowsy){t='הנהג עייף!';c='bad'}
else if(s.eyes_state=='unknown')t='לא זוהו פנים';
else{t='הנהג ער';c=''}
$('eyes').textContent=s.camera_online?E[s.eyes_state]:'-';$('closed').textContent=s.closed_seconds+' שניות';
$('last').textContent=s.last_closure_seconds+' שניות';
$('mouth').textContent=M[s.mouth_state]+(s.mouth_wide_seconds?' ('+s.mouth_wide_seconds+' שניות)':'');
$('raw').textContent=(s.eye_open??'-')+' / '+(s.mouth_open??'-')}catch(e){}
$('msg').textContent=t;$('msg').className=c;setTimeout(tick,200)}tick()</script></html>"""


@app.route("/")
def index():
    return PAGE


def local_ip():
    """כתובת המחשב ברשת. connect ב-UDP לא שולח כלום, רק בוחר כרטיס רשת."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


if __name__ == "__main__":
    ip = local_ip()
    print(f"ESP32-CAM   SERVER_URL = http://{ip}:{PORT}/detect")
    print(f"alert_board STATUS_URL = http://{ip}:{PORT}/status")
    print(f"Live view:  http://localhost:{PORT}/", flush=True)
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    app.run(host=HOST, port=PORT, threaded=True)
