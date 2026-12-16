/*
 * לוח ההתראה: ESP32 (CS-IOT / DevKit) עם מסך OLED ומודול MP3
 *
 * מאחד את screen/sketch_dec16c ואת audio/sketch_dec16b.
 * הלוח שואל את השרת במחשב כמה פעמים בשנייה אם הנהג עייף:
 *   העיניים סגורות 3 שניות  -> הודעה על המסך + השמעת 001.mp3
 *   העיניים נפתחו           -> מסך ריק, השמע נעצר
 * את מספר השניות משנים ב-server.py (DROWSY_SECONDS), לא כאן.
 *
 * חיבורים:
 *   מסך OLED (SSD1306, I2C):  SDA = GPIO21, SCL = GPIO22
 *   מודול MP3 (DFPlayer):     GPIO16 = RX2, GPIO17 = TX2
 *   KEY1 (GPIO19) = בדיקת שמע,  KEY2 (GPIO23) = השתקה
 *
 * כרטיס SD: FAT32, תיקייה 01 ובתוכה 001.mp3
 * ספריות:   U8g2, DFRobotDFPlayerMini
 * לוח:      ESP32 Dev Module,  Serial Monitor: 115200
 */

#include <Arduino.h>
#include <WiFi.h>
#include <HTTPClient.h>
#include <Wire.h>
#include <U8g2lib.h>
#include <DFRobotDFPlayerMini.h>

// ======== לשנות לפי הרשת והמחשב שלך ========
const char* WIFI_SSID     = "Modin-Students";
const char* WIFI_PASSWORD = "";
const char* STATUS_URL    = "http://192.168.20.79:5000/status";  // השרת מדפיס את הכתובת כשהוא עולה
// ===========================================

#define MP3_RX   16
#define MP3_TX   17
#define KEY1_PIN 19
#define KEY2_PIN 23

const int  FOLDER_NUMBER = 1;     // התיקייה /01
const int  TRACK_NUMBER  = 1;     // הקובץ 001.mp3
const int  VOLUME        = 25;    // 0 - 30
const bool REPEAT_AUDIO  = true;  // לנגן שוב ושוב כל עוד העיניים סגורות

const unsigned long POLL_MS = 300;  // כל כמה זמן לשאול את השרת
const int MAX_FAILURES = 5;         // אחרי כמה כישלונות רצופים להציג "No server"

U8G2_SSD1306_128X64_NONAME_F_HW_I2C u8g2(U8G2_R0, U8X8_PIN_NONE);
HardwareSerial mp3Serial(2);
DFRobotDFPlayerMini player;

bool mp3Ready = false;
bool alertOn = false;
bool serverLost = false;
int failures = 0;
unsigned long lastPoll = 0;
unsigned long playStarted = 0;

// ---------- מסך ----------
void showLines(const char* a, const char* b = "", const char* c = "") {
  u8g2.clearBuffer();
  u8g2.drawStr(0, 15, a);
  u8g2.drawStr(0, 32, b);
  u8g2.drawStr(0, 52, c);
  u8g2.sendBuffer();
}

void clearScreen() {
  u8g2.clearBuffer();
  u8g2.sendBuffer();
}

// ---------- שמע ----------
void playMessage() {
  if (!mp3Ready) return;
  player.playFolder(FOLDER_NUMBER, TRACK_NUMBER);
  playStarted = millis();
}

void stopMessage() {
  if (mp3Ready) player.stop();
}

void initMp3() {
  mp3Serial.begin(9600, SERIAL_8N1, MP3_RX, MP3_TX);
  delay(1000);  // זמן למודול לקרוא את הכרטיס
  mp3Ready = player.begin(mp3Serial, /*isACK=*/true, /*doReset=*/true);
  if (!mp3Ready) {
    // ממשיכים בלי שמע, כדי שלפחות ההתראה על המסך תעבוד
    Serial.println("מודול ה-MP3 לא עונה. לבדוק כרטיס SD (FAT32, 01/001.mp3) וחיבורים 16/17");
    showLines("MP3 error", "Check SD card");
    delay(2000);
    return;
  }
  player.setTimeOut(500);
  player.volume(VOLUME);
  player.EQ(DFPLAYER_EQ_NORMAL);
  player.outputDevice(DFPLAYER_DEVICE_SD);
  delay(200);
  Serial.println("מודול MP3 מוכן");
}

void handleMp3Events() {
  if (!mp3Ready || !player.available()) return;
  uint8_t type = player.readType();
  int value = player.read();
  if (type == DFPlayerPlayFinished) {
    // המודול שולח לפעמים את הודעת הסיום פעמיים, לכן מתעלמים מהודעה מיד אחרי התחלת ניגון
    if (alertOn && REPEAT_AUDIO && millis() - playStarted > 1000) playMessage();
  } else if (type == DFPlayerError) {
    Serial.printf("שגיאת MP3, קוד %d (לבדוק את שם הקובץ בכרטיס)\n", value);
  }
}

// ---------- התראה ----------
void setAlert(bool on) {
  if (on == alertOn) return;  // פועלים רק כשהמצב משתנה
  alertOn = on;
  if (on) {
    Serial.println("הנהג עייף! התראה פועלת");
    showLines("The driver", "is tired!", "Needs rest");
    playMessage();
  } else {
    Serial.println("ההתראה נעצרה");
    clearScreen();
    stopMessage();
  }
}

// ---------- רשת ----------
void connectWiFi() {
  setAlert(false);
  showLines("Connecting", "to WiFi...");
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  WiFi.setSleep(false);
  Serial.print("Connecting to WiFi");
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }
  Serial.print("\nConnected. ESP32 IP: ");
  Serial.println(WiFi.localIP());
  clearScreen();
  failures = 0;
  serverLost = false;
}

void pollServer() {
  HTTPClient http;
  http.setConnectTimeout(1000);
  http.setTimeout(1000);
  http.begin(STATUS_URL);
  int code = http.GET();
  String body = (code == 200) ? http.getString() : "";
  http.end();

  if (code != 200) {
    Serial.printf("HTTP error: %d\n", code);
    if (++failures >= MAX_FAILURES && !serverLost) {
      serverLost = true;
      setAlert(false);
      showLines("No server", "Check PC");
    }
    return;
  }

  failures = 0;
  if (serverLost) {
    serverLost = false;
    clearScreen();
  }
  setAlert(body.indexOf("\"drowsy\":true") >= 0);
}

void handleButtons() {
  static bool key1Was = false, key2Was = false;
  bool key1 = digitalRead(KEY1_PIN) == LOW;
  bool key2 = digitalRead(KEY2_PIN) == LOW;
  if (key1 && !key1Was) playMessage();
  if (key2 && !key2Was) stopMessage();
  key1Was = key1;
  key2Was = key2;
}

void setup() {
  Serial.begin(115200);
  pinMode(KEY1_PIN, INPUT_PULLUP);
  pinMode(KEY2_PIN, INPUT_PULLUP);

  u8g2.begin();
  u8g2.setFont(u8g2_font_ncenB10_tr);
  showLines("Starting...");

  initMp3();
  connectWiFi();
}

void loop() {
  if (WiFi.status() != WL_CONNECTED) connectWiFi();

  handleButtons();
  handleMp3Events();

  if (millis() - lastPoll >= POLL_MS) {
    lastPoll = millis();
    pollServer();
  }
  delay(10);
}
