/*
  ESP32-CAM (AI Thinker) -> שולח תמונות לשרת במחשב ומקבל תשובה אם זוהו פנים.

  מה הקוד עושה:
   1. מתחבר ל-WiFi
   2. מצלם תמונת JPEG (VGA 640x480)
   3. שולח אותה ב-HTTP POST לשרת: http://<IP-של-המחשב>:5000/detect
   4. מקבל JSON כמו {"face":true,"eyes_state":"open",...}
   5. מדליק את הנורית האדומה בגב הלוח (GPIO 33) כשיש פנים, ומדפיס ל-Serial

  לוח ב-Arduino IDE:  "AI Thinker ESP32-CAM"
  Serial Monitor:     115200
*/

#include <WiFi.h>
#include <HTTPClient.h>
#include "esp_camera.h"

// ======== לשנות לפי הרשת והמחשב שלך ========
const char* WIFI_SSID     = "Modin-Students";
const char* WIFI_PASSWORD = "";
const char* SERVER_URL    = "http://192.168.18.71:5000/detect";  // ה-IP שהשרת מדפיס כשהוא עולה
// ===========================================

const int LED_PIN = 33;          // נורית אדומה קטנה, פעילה ב-LOW
const int OUTPUT_PIN = -1;       // אופציונלי: פין לבאזר/ממסר (למשל 12). -1 = לא בשימוש
const int WIRE_TX_PIN = 13;      // D13 בתושבת -> D32 בלוח ההתראה (וגם GND ל-GND)
const int WIRE_RX_UNUSED = 14;   // לא מחובר, רק כדי שהיציאה הטורית לא תתפוס פין של המצלמה
const int FRAME_DELAY_MS = 20;  // השהיה בין תמונות

// פינים של מצלמת AI Thinker ESP32-CAM
#define PWDN_GPIO_NUM     32
#define RESET_GPIO_NUM    -1
#define XCLK_GPIO_NUM      0
#define SIOD_GPIO_NUM     26
#define SIOC_GPIO_NUM     27
#define Y9_GPIO_NUM       35
#define Y8_GPIO_NUM       34
#define Y7_GPIO_NUM       39
#define Y6_GPIO_NUM       36
#define Y5_GPIO_NUM       21
#define Y4_GPIO_NUM       19
#define Y3_GPIO_NUM       18
#define Y2_GPIO_NUM        5
#define VSYNC_GPIO_NUM    25
#define HREF_GPIO_NUM     23
#define PCLK_GPIO_NUM     22

bool initCamera() {
  camera_config_t config = {};
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer   = LEDC_TIMER_0;
  config.pin_d0 = Y2_GPIO_NUM;
  config.pin_d1 = Y3_GPIO_NUM;
  config.pin_d2 = Y4_GPIO_NUM;
  config.pin_d3 = Y5_GPIO_NUM;
  config.pin_d4 = Y6_GPIO_NUM;
  config.pin_d5 = Y7_GPIO_NUM;
  config.pin_d6 = Y8_GPIO_NUM;
  config.pin_d7 = Y9_GPIO_NUM;
  config.pin_xclk = XCLK_GPIO_NUM;
  config.pin_pclk = PCLK_GPIO_NUM;
  config.pin_vsync = VSYNC_GPIO_NUM;
  config.pin_href = HREF_GPIO_NUM;
  config.pin_sccb_sda = SIOD_GPIO_NUM;
  config.pin_sccb_scl = SIOC_GPIO_NUM;
  config.pin_pwdn = PWDN_GPIO_NUM;
  config.pin_reset = RESET_GPIO_NUM;
  config.xclk_freq_hz = 20000000;
  config.pixel_format = PIXFORMAT_JPEG;
  config.frame_size = psramFound() ? FRAMESIZE_VGA : FRAMESIZE_QVGA;  // 640x480, כדי שהעיניים יהיו ברורות
  config.jpeg_quality = 12;             // 10-63, מספר נמוך = איכות גבוהה
  config.fb_count = psramFound() ? 2 : 1;
  config.fb_location = psramFound() ? CAMERA_FB_IN_PSRAM : CAMERA_FB_IN_DRAM;
  config.grab_mode = CAMERA_GRAB_LATEST; // תמיד התמונה העדכנית ביותר

  esp_err_t err = esp_camera_init(&config);
  if (err != ESP_OK) {
    Serial.printf("Camera init failed: 0x%x\n", err);
    return false;
  }
  return true;
}

void connectWiFi() {
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  WiFi.setSleep(false);  // חשוב למהירות
  Serial.print("Connecting to WiFi");
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }
  Serial.print("\nConnected. ESP32 IP: ");
  Serial.println(WiFi.localIP());
}

void setFaceOutput(bool face) {
  digitalWrite(LED_PIN, face ? LOW : HIGH);  // LOW = דלוק
  if (OUTPUT_PIN >= 0) digitalWrite(OUTPUT_PIN, face ? HIGH : LOW);
}

void setup() {
  Serial.begin(115200);
  Serial1.begin(9600, SERIAL_8N1, WIRE_RX_UNUSED, WIRE_TX_PIN);
  pinMode(LED_PIN, OUTPUT);
  digitalWrite(LED_PIN, HIGH);
  if (OUTPUT_PIN >= 0) pinMode(OUTPUT_PIN, OUTPUT);

  if (!initCamera()) {
    delay(3000);
    ESP.restart();
  }
  connectWiFi();
}

void loop() {
  if (WiFi.status() != WL_CONNECTED) {
    connectWiFi();
  }

  camera_fb_t* fb = esp_camera_fb_get();
  if (!fb) {
    Serial.println("Capture failed");
    delay(200);
    return;
  }

  HTTPClient http;
  http.begin(SERVER_URL);
  http.setTimeout(3000);
  http.addHeader("Content-Type", "image/jpeg");
  int code = http.POST(fb->buf, fb->len);
  esp_camera_fb_return(fb);  // משחררים את הזיכרון מיד

  if (code == 200) {
    String body = http.getString();
    // בדיקה פשוטה בלי ספריית JSON
    bool face = body.indexOf("\"face\":true") >= 0;
    bool eyesOpen = body.indexOf("\"eyes_state\":\"open\"") >= 0;
    setFaceOutput(face);
    // D = הנהג עייף, A = הכול תקין
    Serial1.write(body.indexOf("\"drowsy\":true") >= 0 ? 'D' : 'A');
    if (!face) {
      Serial.println("Face: NO");
    } else if (eyesOpen) {
      Serial.println("Face: YES   Eyes: OPEN");
    } else {
      Serial.println("Face: YES   Eyes: CLOSED");
    }
  } else {
    Serial.printf("HTTP error: %d (%s)\n", code, http.errorToString(code).c_str());
    setFaceOutput(false);
    Serial1.write('E');  // אין תשובה מהשרת
  }
  http.end();

  delay(FRAME_DELAY_MS);
}
