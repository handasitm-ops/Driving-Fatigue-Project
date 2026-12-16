/*
 * לוח CS-IOT (ESP32) - השמעת הודעה מוקלטת מכרטיס SD דרך מודול ה-MP3 שעל הלוח
 *
 * מודול ה-MP3 (מסוג DFPlayer Mini) מחזיק את כרטיס ה-SD ומפעיל את הרמקול.
 * ה-ESP32 רק שולח לו פקודות דרך UART2:
 *   GPIO16 = RX2  (מקבל מהמודול)
 *   GPIO17 = TX2  (שולח למודול)
 *
 * ספרייה: DFRobotDFPlayerMini (של DFRobot) - להתקין דרך Library Manager
 *
 * כרטיס SD: FAT32, עד 32GB. בשורש הכרטיס תיקייה בשם 01
 * ובתוכה קובץ בשם 001.mp3 (ההודעה). קובץ נוסף: 002.mp3 וכו'.
 *
 * הפעלה:
 *   - ההודעה מתנגנת פעם אחת כשהלוח נדלק
 *   - KEY1 (GPIO19) = לנגן שוב
 *   - KEY2 (GPIO23) = לעצור
 *   - Serial Monitor (115200): p = נגן,  s = עצור,  + / - = עוצמה
 */

#include <Arduino.h>
#include <DFRobotDFPlayerMini.h>

// ===== הגדרות =====
#define MP3_RX   16      // RX של ה-ESP32 (מחובר ל-TX של המודול)
#define MP3_TX   17      // TX של ה-ESP32 (מחובר ל-RX של המודול)
#define KEY1_PIN 19      // לחצן נגן
#define KEY2_PIN 23      // לחצן עצור

const int  FOLDER_NUMBER  = 1;     // 1 = התיקייה /01
const int  TRACK_NUMBER   = 1;     // 1 = הקובץ 001.mp3
int        volume         = 25;    // 0 - 30
const bool PLAY_ON_START  = true;  // לנגן אוטומטית בהדלקה

HardwareSerial mp3Serial(2);       // UART2
DFRobotDFPlayerMini player;

void playMessage() {
  Serial.printf("מנגן /%02d/%03d.mp3\n", FOLDER_NUMBER, TRACK_NUMBER);
  player.playFolder(FOLDER_NUMBER, TRACK_NUMBER);   // מנגן /01/001.mp3
}

void stopMessage() {
  player.stop();
  Serial.println("נעצר");
}

void setup() {
  Serial.begin(115200);
  delay(500);

  pinMode(KEY1_PIN, INPUT_PULLUP);
  pinMode(KEY2_PIN, INPUT_PULLUP);

  mp3Serial.begin(9600, SERIAL_8N1, MP3_RX, MP3_TX);
  delay(1000);   // זמן למודול לקרוא את הכרטיס

  Serial.println("מתחבר למודול MP3...");
  if (!player.begin(mp3Serial, /*isACK=*/true, /*doReset=*/true)) {
    Serial.println("המודול לא עונה! לבדוק:");
    Serial.println(" 1. שכרטיס ה-SD בפנים ובפורמט FAT32");
    Serial.println(" 2. שיש תיקייה 01 ובה 001.mp3");
    Serial.println(" 3. אם עדיין לא עובד: להחליף בין 16 ל-17 בקוד");
    while (true) delay(1000);
  }
  Serial.println("מודול MP3 מוכן");

  player.setTimeOut(500);
  player.volume(volume);
  player.EQ(DFPLAYER_EQ_NORMAL);
  player.outputDevice(DFPLAYER_DEVICE_SD);
  delay(200);

  Serial.printf("קבצים בכרטיס: %d\n", player.readFileCounts());

  if (PLAY_ON_START) playMessage();
}

void loop() {
  // --- לחצנים (לחוץ = LOW) ---
  if (digitalRead(KEY1_PIN) == LOW) {
    playMessage();
    delay(300);
    while (digitalRead(KEY1_PIN) == LOW) delay(10);
  }
  if (digitalRead(KEY2_PIN) == LOW) {
    stopMessage();
    delay(300);
    while (digitalRead(KEY2_PIN) == LOW) delay(10);
  }

  // --- פקודות מה-Serial Monitor ---
  if (Serial.available()) {
    char c = Serial.read();
    if (c == 'p') playMessage();
    if (c == 's') stopMessage();
    if (c == '+' && volume < 30) { player.volume(++volume); Serial.printf("עוצמה: %d\n", volume); }
    if (c == '-' && volume > 0)  { player.volume(--volume); Serial.printf("עוצמה: %d\n", volume); }
  }

  // --- הודעות מהמודול (סוף שיר / שגיאה) ---
  if (player.available()) {
    uint8_t type = player.readType();
    int value = player.read();
    if (type == DFPlayerPlayFinished) Serial.println("ההודעה הסתיימה");
    else if (type == DFPlayerCardRemoved) Serial.println("כרטיס SD הוצא");
    else if (type == DFPlayerCardInserted) Serial.println("כרטיס SD הוכנס");
    else if (type == DFPlayerError) Serial.printf("שגיאת מודול, קוד %d (קובץ לא נמצא? לבדוק את שם הקובץ)\n", value);
  }
}

