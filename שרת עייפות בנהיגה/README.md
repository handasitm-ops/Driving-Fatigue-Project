# שרת זיהוי פנים ל-ESP32-CAM (AI Thinker)

ה-ESP32-CAM מצלם ושולח JPEG למחשב. המחשב מזהה פנים ועיניים עם OpenCV ומחזיר JSON. ה-ESP לא מעבד כלום.

```
ESP32-CAM --POST /detect (JPEG)--> PC (Flask + OpenCV)
ESP32-CAM <---- {"face":true,"faces":1,"eyes":2,"ms":12} ----
```

## קבצים
- `server.py`: השרת במחשב
- `requirements.txt`: ספריות Python
- `esp32_cam_client/esp32_cam_client.ino`: הקוד ל-ESP32-CAM

## 1. הפעלת השרת במחשב
```
pip install -r requirements.txt
python server.py
```
השרת מדפיס שורה כמו `http://192.168.1.23:5000/detect`. את הכתובת הזאת מעתיקים לקוד של ה-ESP.
- צריך את OpenCV 4.x. בגרסה 5 הוציאו את מזהי ה-Haar מהחבילה הראשית, וה-requirements כבר נועל לגרסה 4.
- ב-Windows, כשהחומת אש שואלת, צריך לאשר את Python ברשת **פרטית**. אחרת ה-ESP לא יוכל להתחבר לשרת.
- צפייה חיה בתמונה עם המסגרות: פותחים בדפדפן `http://<IP>:5000/`.

## 2. צריבת ה-ESP32-CAM
1. ב-Arduino IDE מתקינים את Boards Manager → **esp32 by Espressif**.
2. בוחרים לוח **AI Thinker ESP32-CAM**.
3. בקובץ ה-ino משנים את `WIFI_SSID`, את `WIFI_PASSWORD` ואת `SERVER_URL`.
4. צורבים. בלוח בלי MB חייבים לחבר GPIO0 ל-GND בזמן הצריבה, ואז לנתק ולאפס.
5. פותחים Serial Monitor במהירות 115200. אמורות להופיע שורות `FACE DETECTED` או `no face`.

כשיש פנים, הנורית האדומה הקטנה בגב הלוח (GPIO 33) נדלקת. אפשר לחבר באזר או ממסר עם `OUTPUT_PIN`.

ה-ESP והמחשב צריכים להיות מחוברים לאותה רשת WiFi.

## תקלות נפוצות
| תופעה | פתרון |
|---|---|
| `HTTP error: -1` | ה-IP שגוי, או שחומת האש חוסמת את פורט 5000 |
| `Camera init failed` | צריך ספק כוח של 5V לפחות 2A, ולוודא שהכבל של המצלמה מחובר טוב |
| לא מזהה פנים | לשפר את התאורה, לשים את הפנים מול המצלמה, או לעבור ל-`FRAMESIZE_VGA` |

## הרחבה לזיהוי עייפות
כל העיבוד נמצא בפונקציה `analyze()` ב-`server.py`. היא כבר סופרת עיניים בכל פנים, והתשובה כוללת את השדה `eyes`.
השלב הבא: לספור כמה פריימים ברצף הפנים מזוהות אבל העיניים לא, ואחרי כ-1.5 שניות להחזיר `"drowsy": true`.
לדיוק גבוה יותר אפשר לעבור ל-MediaPipe Face Mesh ולחשב EAR (יחס פתיחת העין).
