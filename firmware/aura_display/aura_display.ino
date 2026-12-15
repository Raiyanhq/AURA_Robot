// AURA screen, 240x320 portrait, TFT_eSPI. Shows only what the robot measures.
//
// Pi -> screen, about 10 per second (see aura/protocol.py):
//   A2|state|detail|dist_mm|speed_x10|travel_cm|togo_cm|batt_mv|wifi_pct|sweep|flags*XX
//     sweep: 7 distances in mm, robot's left to right. flags: 1 run active, 2 person,
//     working parts: 8 distance sensor, 16 camera, 32 voice, 64 motors.
// While scanning, the Pi also sends the camera picture:  J|length  then that many JPEG bytes.
// Screen -> Pi:  FR (picture drawn), BTN|tap (check in / cancel), BTN|hold (staff start,
//   held 3 s), BTN|stop (touched during a run),
//   and every 2 s  ACK|fw|good_lines|free_heap|state|touch_pin
// "SHOT" returns the screen's pixels, for checking the design remotely.
// If the robot stops sending, it says NO SIGNAL. There is no demo or simulated data.
#include <TFT_eSPI.h>
#include <TJpg_Decoder.h>
#include <math.h>

#define FW_VERSION 5
#define BAUD 460800
#define TOUCH_IRQ 36          // XPT2046 "pen down": LOW while the screen is pressed
const int W = 240;
const int HALO = 176, HALO_X = (W - HALO) / 2, HALO_Y = 34, C = HALO / 2;
const int TEXT_Y = 213, VITALS_Y = 258, VITALS_H = 29, STATS_Y = 287;
const unsigned long HOLD_MS = 3000, TAP_MAX_MS = 1500, ARM_MS = 1000;
const int CAM = 240, CAM_Y = 44;           // the camera picture while scanning
const int MAX_JPEG = 24000;
const unsigned long SIGNAL_TIMEOUT_MS = 2000;

TFT_eSPI tft;
TFT_eSprite halo(&tft), header(&tft), label(&tft), vitals(&tft), stats(&tft);

uint16_t BG, FG, MUTED, FAINT;

struct Data {
  String state = "NO SIGNAL", detail = "waiting for robot";
  long dist = -1, speed10 = -1, travel = -1, togo = -1, battMv = -1, wifi = -1, flags = 0;
  long sweep[7] = {-1, -1, -1, -1, -1, -1, -1};
} data;

unsigned long lastGood = 0, lastAck = 0, lastVitals = 0;
unsigned long releasedSince = 0, pressedSince = 0;
bool armed = false, fired = false;   // touch: only after the pin has been seen released
unsigned long lastDown = 0;
bool camMode = false;
long pictures = 0;                   // camera pictures received whole and drawn
String drawnFooter;
static uint8_t jpeg[MAX_JPEG];
float holding = 0;                   // 0..1 progress of a press-and-hold
long goodLines = 0;
bool linked = false, ready = false;
String rx;
String drawnHeader, drawnLabel, drawnStats;
float glow = 0;

uint16_t accent(const String &s) {
  if (s == "READY")        return tft.color565(120, 170, 255);
  if (s == "STARTING")     return tft.color565(150, 140, 255);
  if (s == "MOVING")       return tft.color565(46, 222, 200);
  if (s == "TURNING")      return tft.color565(46, 200, 232);
  if (s == "WAITING")      return tft.color565(255, 184, 76);
  if (s == "LOOKING")      return tft.color565(190, 140, 255);
  if (s == "ARRIVED")      return tft.color565(110, 232, 130);
  if (s == "STOPPED")      return tft.color565(255, 106, 120);
  if (s == "SENSOR ERROR") return tft.color565(255, 106, 120);
  if (s == "HELLO")        return tft.color565(255, 150, 200);
  if (s == "RETURNING")    return tft.color565(90, 190, 255);
  if (s == "HOME")         return tft.color565(110, 232, 130);
  if (s == "WELCOME")      return tft.color565(110, 232, 130);
  if (s == "SCAN")         return tft.color565(120, 170, 255);
  if (s == "NEXT")         return tft.color565(120, 170, 255);
  if (s == "SORRY")        return tft.color565(255, 184, 76);
  return tft.color565(110, 118, 134);
}

// ---------- drawing helpers ----------
int trackedWidth(TFT_eSprite &s, const String &t, int gap) {
  int total = -gap;
  for (char c : t) total += s.textWidth(String(c)) + gap;
  return total;
}

void tracked(TFT_eSprite &s, const String &t, int x, int y, int gap) {
  s.setTextDatum(TL_DATUM);
  for (char c : t) {
    s.drawString(String(c), x, y);
    x += s.textWidth(String(c)) + gap;
  }
}

// Angles here: 0 = top, clockwise. TFT_eSPI counts from the bottom.
void arc(int r, int thick, float from, float length, uint16_t colour, uint16_t behind) {
  if (length < 1) return;
  if (length > 359) length = 359.9;
  float a = fmod(from + 180 + 720, 360), b = a + length;
  if (b <= 360) {
    halo.drawSmoothArc(C, C, r, r - thick, a, b, colour, behind, true);
  } else {
    halo.drawSmoothArc(C, C, r, r - thick, a, 360, colour, behind, false);
    halo.drawSmoothArc(C, C, r, r - thick, 0, b - 360, colour, behind, false);
  }
}

// ---------- header: name, wifi, battery ----------
void drawHeader() {
  String key = String(data.wifi / 25) + "," + String(data.battMv / 100) + "," + String(linked);
  if (key == drawnHeader) return;
  drawnHeader = key;
  header.fillSprite(BG);
  header.setFreeFont(&FreeSansBold9pt7b);
  header.setTextColor(FG, BG);
  tracked(header, "AURA", 16, 9, 7);
  if (linked) {
    int x = 224;
    if (data.battMv >= 0) {
      bool low = data.battMv < 7500;
      uint16_t col = low ? accent("STOPPED") : MUTED;
      header.setTextFont(1);
      header.setTextColor(col, BG);
      header.setTextDatum(TR_DATUM);
      String volts = String(data.battMv / 1000.0, 1) + "V";
      header.drawString(volts, x, 13);
      x -= header.textWidth(volts) + 8;
    }
    if (data.wifi >= 0) {
      for (int i = 0; i < 4; i++)
        header.fillRect(x - 18 + i * 5, 19 - (i + 1) * 3, 3, (i + 1) * 3, data.wifi > i * 25 ? FG : FAINT);
    }
  }
  header.pushSprite(0, 0);
}

// ---------- the halo: glow = state, ring = real distance, comet = real motion ----------
void drawHalo(unsigned long now) {
  const uint16_t colour = accent(data.state);
  const float t = now / 1000.0;
  const String &s = data.state;

  float target = 0.30;
  if (s == "READY")            target = 0.22 + 0.12 * sin(t * 1.6);
  else if (s == "WAITING")     target = 0.30 + 0.22 * sin(t * 4.5);
  else if (s == "MOVING" || s == "TURNING" || s == "RETURNING") target = 0.40;
  else if (s == "HELLO" || s == "NEXT") target = 0.34 + 0.12 * sin(t * 2.4);
  else if (s == "HOME")        target = 0.40;
  else if (s == "WELCOME")     target = 0.48 + 0.08 * sin(t * 3);
  else if (s == "ARRIVED")     target = 0.48 + 0.08 * sin(t * 3);
  else if (s == "STOPPED" || s == "SENSOR ERROR") target = 0.38;
  else if (!linked)            target = 0.10 + 0.06 * sin(t * 1.2);
  glow += (target - glow) * 0.25;

  halo.fillSprite(BG);
  for (int r = 87; r >= 46; r -= 1) {          // soft aura, strongest at the ring
    float d = (r - 68) / (r > 68 ? 9.0 : 11.0);
    float a = glow * exp(-d * d);
    halo.fillCircle(C, C, r, tft.alphaBlend((uint8_t)(a * 255), colour, BG));
  }
  halo.fillCircle(C, C, 46, BG);

  uint16_t under = tft.alphaBlend((uint8_t)(glow * 255), colour, BG);
  // distance gauge: 270 degrees, gap at the bottom (hidden behind the check-in button)
  if (s != "HELLO" && s != "NEXT") {
    arc(69, 4, 225, 270, tft.alphaBlend(46, FG, BG), under);
    if (linked && data.dist >= 0) {
      float fraction = constrain(data.dist / 2300.0, 0.0, 1.0);
      arc(69, 4, 225, 270 * fraction, data.dist <= 250 ? accent("WAITING") : colour, under);
      float end = (225 + 270 * fraction) * DEG_TO_RAD;
      halo.fillSmoothCircle(C + sin(end) * 67, C - cos(end) * 67, 4, FG, under);
    }
  }
  // motion and search animations
  if (holding > 0) {
    arc(83, 3, 0, 360 * holding, FG, BG);
  } else if (s == "MOVING" || s == "TURNING" || s == "STARTING" || s == "RETURNING") {
    float speed = s == "STARTING" ? 90 : 150 + constrain(data.speed10, 0L, 200L);
    float head = fmod(t * speed, 360);
    for (int i = 0; i < 7; i++)
      arc(83, 3, fmod(head - i * 11 + 360, 360), 10, tft.alphaBlend(255 - i * 36, colour, BG), BG);
  } else if (s == "LOOKING") {
    float sweep = 70 * sin(t * 2.6);
    arc(83, 3, fmod(sweep - 18 + 360, 360), 36, colour, BG);
  }

  halo.setTextDatum(MC_DATUM);
  if (linked && (s == "HELLO" || s == "NEXT")) {   // a button: check in, or go on
    int r = 62 + (int)(3 * sin(t * 4));
    halo.fillSmoothCircle(C, C, r, colour, under);
    halo.setFreeFont(&FreeSansBold18pt7b);
    halo.setTextColor(BG, colour);
    halo.drawString(s == "HELLO" ? "SCAN" : "NEXT", C, C - 10);
    halo.setTextFont(2);
    halo.drawString(s == "HELLO" ? "tap to check in" : "tap to continue", C, C + 24);
  } else if (!linked) {
    halo.setFreeFont(&FreeSans12pt7b);
    halo.setTextColor(MUTED, BG);
    halo.drawString("...", C, C - 4);
  } else if (s == "ARRIVED" || s == "HOME" || s == "WELCOME") {
    halo.drawWideLine(C - 22, C + 1, C - 7, C + 16, 7, FG, BG);
    halo.drawWideLine(C - 7, C + 16, C + 24, C - 16, 7, FG, BG);
  } else if (data.dist < 0) {
    halo.drawWideLine(C - 14, C - 4, C + 14, C - 4, 4, MUTED, BG);
    halo.setTextFont(1);
    halo.setTextColor(MUTED, BG);
    halo.drawString("NO READING", C, C + 22);
  } else if (data.dist >= 2300) {
    halo.setFreeFont(&FreeSansBold12pt7b);
    halo.setTextColor(FG, BG);
    halo.drawString("CLEAR", C, C - 6);
    halo.setTextFont(1);
    halo.setTextColor(MUTED, BG);
    halo.drawString("BEYOND 2.3 M", C, C + 20);
  } else {
    halo.setFreeFont(&FreeSansBold24pt7b);
    halo.setTextColor(FG, BG);
    halo.drawString(String(data.dist / 10), C, C - 8);
    halo.setTextFont(1);
    halo.setTextColor(MUTED, BG);
    halo.drawString("CM AHEAD", C, C + 24);
  }
  halo.pushSprite(HALO_X, HALO_Y);
}

// ---------- state name and reason ----------
void drawLabel() {
  String key = data.state + "|" + data.detail;
  if (key == drawnLabel) return;
  drawnLabel = key;
  label.fillSprite(BG);
  label.setFreeFont(&FreeSansBold12pt7b);
  label.setTextColor(accent(data.state), BG);
  int gap = data.state.length() > 9 ? 2 : 5;
  tracked(label, data.state, (W - trackedWidth(label, data.state, gap)) / 2, 1, gap);
  if (data.state == "WELCOME") {             // the patient's name, large
    label.setFreeFont(&FreeSansBold12pt7b);
    label.setTextColor(FG, BG);
  } else {
    label.setTextFont(2);
    label.setTextColor(MUTED, BG);
  }
  label.setTextDatum(TC_DATUM);
  String detail = data.detail;
  while (detail.length() && label.textWidth(detail) > W - 20) detail.remove(detail.length() - 1);
  label.drawString(detail, W / 2, 27);
  label.pushSprite(0, TEXT_Y);
}

// ---------- working parts, or the radar just after the sensor has looked around ----------
void drawVitals(unsigned long now) {
  if (now - lastVitals < 200) return;
  lastVitals = now;
  vitals.fillSprite(BG);
  vitals.drawFastHLine(16, 0, W - 32, FAINT);
  vitals.setTextFont(1);
  vitals.setTextDatum(TL_DATUM);

  bool looked = false;
  for (int i = 0; i < 7; i++)
    if (i != 3 && data.sweep[i] >= 0) looked = true;

  if (linked && looked) {
    vitals.setTextColor(MUTED, BG);
    vitals.drawString("AROUND ME", 20, 11);
    for (int i = 0; i < 7; i++) {
      long mm = data.sweep[i];
      int bx = 120 + i * 15;
      if (mm < 0) { vitals.fillRect(bx + 3, 23, 3, 2, FAINT); continue; }
      float near = 1.0 - constrain(mm / 1500.0, 0.0, 1.0);    // taller = closer
      int h = 3 + (int)(near * 20);
      uint16_t colour = mm <= 250 ? accent("STOPPED") : mm <= 600 ? accent("WAITING") : accent("MOVING");
      vitals.fillRect(bx, 25 - h, 10, h, colour);
    }
  } else {
    const char *names[4] = {"SENSOR", "CAMERA", "VOICE", "MOTORS"};
    for (int i = 0; i < 4; i++) {
      int cx = 30 + i * 60;
      uint16_t dot = !linked ? FAINT : (data.flags & (8 << i)) ? accent("HOME") : accent("STOPPED");
      vitals.fillSmoothCircle(cx, 8, 3, dot, BG);
      vitals.setTextColor(MUTED, BG);
      vitals.setTextDatum(TC_DATUM);
      vitals.drawString(names[i], cx, 16);
    }
  }
  vitals.pushSprite(0, VITALS_Y);
}

// ---------- scanning: the camera picture, live ----------
bool drawBlock(int16_t x, int16_t y, uint16_t w, uint16_t h, uint16_t *pixels) {
  if (y < CAM_Y + CAM) tft.pushImage(x, y, w, h, pixels);
  return true;
}

void corners() {
  const int inset = 36, len = 30, t = 4;
  const int l = inset, r = CAM - inset, top = CAM_Y + inset, bottom = CAM_Y + CAM - inset;
  uint16_t c = accent("WELCOME");
  tft.fillRect(l, top, len, t, c);            tft.fillRect(l, top, t, len, c);
  tft.fillRect(r - len, top, len, t, c);      tft.fillRect(r - t, top, t, len, c);
  tft.fillRect(l, bottom - t, len, t, c);     tft.fillRect(l, bottom - len, t, len, c);
  tft.fillRect(r - len, bottom - t, len, t, c); tft.fillRect(r - t, bottom - len, t, len, c);
}

void cameraScreen() {
  if (!camMode) {
    camMode = true;
    drawnFooter = "";
    tft.fillScreen(BG);
    tft.setTextDatum(TC_DATUM);
    tft.setFreeFont(&FreeSansBold12pt7b);
    tft.setTextColor(FG, BG);
    tft.drawString("Scan your code", W / 2, 10);
    tft.setTextColor(MUTED, BG);
    tft.drawString("...", W / 2, CAM_Y + CAM / 2);
    corners();
  }
  if (data.detail == drawnFooter) return;
  drawnFooter = data.detail;
  tft.fillRect(0, CAM_Y + CAM + 1, W, 320 - CAM_Y - CAM - 1, BG);
  tft.setTextDatum(TC_DATUM);
  tft.setTextColor(data.detail.startsWith("I don't") ? accent("WAITING") : FG, BG);
  tft.drawString(data.detail, W / 2, CAM_Y + CAM + 8, 2);
  tft.setTextColor(MUTED, BG);
  tft.setTextFont(1);                         // leave the large title font
  tft.drawString("tap to cancel", W / 2, CAM_Y + CAM + 27);
}

void leaveCameraScreen() {
  camMode = false;
  tft.fillScreen(BG);
  drawnHeader = drawnLabel = drawnStats = "";
  lastVitals = 0;
}

void readTouch(unsigned long now);

void receivePicture(long length) {
  if (length <= 0 || length > MAX_JPEG) return;
  long got = 0;
  unsigned long began = millis();
  while (got < length && millis() - began < 600) {
    int waiting = Serial.available();
    if (waiting > 0) got += Serial.readBytes(jpeg + got, min((long)waiting, length - got));
    else readTouch(millis());
  }
  if (got == length && linked && data.state == "SCAN") {
    cameraScreen();
    if (TJpgDec.drawJpg(0, CAM_Y, jpeg, length) == JDR_OK) pictures++;
    corners();
  }
  lastGood = millis();
  Serial.println("FR");                       // ready for the next one
}

// ---------- the screen as a button ----------
void readTouch(unsigned long now) {
  const bool running = data.flags & 1;
  if (digitalRead(TOUCH_IRQ) == HIGH) {
    if (pressedSince && now - lastDown >= 40) {       // a finger has just lifted
      unsigned long held = lastDown - pressedSince;
      if (!fired && !running && held >= 40 && held < TAP_MAX_MS) Serial.println("BTN|tap");
      pressedSince = 0;
      holding = 0;
    }
    if (!releasedSince) releasedSince = now;
    if (now - releasedSince >= ARM_MS) armed = true;
    if (now - releasedSince >= 100) fired = false;
    return;
  }
  releasedSince = 0;
  if (!armed || fired || !linked) return;
  if (!pressedSince) pressedSince = now;
  lastDown = now;
  unsigned long held = now - pressedSince;
  if (running) {                                      // any touch stops a run
    if (held >= 80) { Serial.println("BTN|stop"); fired = true; }
  } else {
    holding = held > 1000 ? min(1.0f, (float)held / HOLD_MS) : 0;
    if (held >= HOLD_MS) { Serial.println("BTN|hold"); fired = true; holding = 0; }
  }
}

// ---------- speed, travelled, remaining ----------
void column(int cx, const String &value, const char *name) {
  stats.setTextDatum(TC_DATUM);
  stats.setFreeFont(&FreeSans9pt7b);
  stats.setTextColor(FG, BG);
  stats.drawString(value, cx, 2);
  stats.setTextFont(1);
  stats.setTextColor(MUTED, BG);
  stats.drawString(name, cx, 23);
}

void drawStats() {
  String speed = linked && data.speed10 >= 0 ? String((data.speed10 + 5) / 10) : "-";
  String travel = linked && data.travel >= 0 ? String(data.travel / 100.0, 2) : "-";
  String togo = linked && data.togo >= 0 ? String(data.togo / 100.0, 2) : "-";
  String key = speed + "|" + travel + "|" + togo;
  if (key == drawnStats) return;
  drawnStats = key;
  stats.fillSprite(BG);
  stats.drawFastVLine(80, 4, 24, FAINT);
  stats.drawFastVLine(160, 4, 24, FAINT);
  column(40, speed, "CM / S");
  column(120, travel, "M DRIVEN");
  column(200, togo, "M TO GO");
  stats.pushSprite(0, STATS_Y);
}

// ---------- serial ----------
void screenshot() {
  static uint16_t row[W];
  Serial.flush();
  delay(50);
  Serial.updateBaudRate(115200);              // the Pi loses bytes on long replies at full speed
  delay(100);
  Serial.printf("SHOT %d %d\n", W, 320);
  for (int y = 0; y < 320; y++) {
    tft.readRect(0, y, W, 1, row);
    Serial.write((uint8_t *)row, sizeof(row));
  }
  Serial.flush();
  delay(50);
  Serial.updateBaudRate(BAUD);
}

void handle(const String &line) {
  if (line == "SHOT") { screenshot(); lastGood = millis(); return; }
  if (line.startsWith("J|")) { receivePicture(line.substring(2).toInt()); return; }
  int star = line.lastIndexOf('*');
  if (!line.startsWith("A2|") || star < 0) return;
  uint8_t sum = 0;
  for (int i = 0; i < star; i++) sum ^= line[i];
  if (sum != strtol(line.c_str() + star + 1, nullptr, 16)) return;    // damaged: ignore
  String f[11];
  int count = 0, start = 0;
  String body = line.substring(0, star);
  while (count < 11) {
    int bar = body.indexOf('|', start);
    f[count++] = body.substring(start, bar < 0 ? body.length() : bar);
    if (bar < 0) break;
    start = bar + 1;
  }
  if (count != 11) return;
  data.state = f[1];
  data.detail = f[2];
  data.dist = f[3].toInt();
  data.speed10 = f[4].toInt();
  data.travel = f[5].toInt();
  data.togo = f[6].toInt();
  data.battMv = f[7].toInt();
  data.wifi = f[8].toInt();
  int at = 0;
  for (int i = 0; i < 7; i++) {
    data.sweep[i] = at < (int)f[9].length() ? f[9].substring(at).toInt() : -1;
    int comma = f[9].indexOf(',', at);
    at = comma < 0 ? f[9].length() : comma + 1;
  }
  data.flags = f[10].toInt();
  lastGood = millis();
  linked = true;
  goodLines++;
}

void readSerial() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\r') continue;
    if (c == '\n') { handle(rx); rx = ""; }
    else if (rx.length() < 220) rx += c;
    else rx = "";
  }
}

void setup() {
  Serial.setRxBufferSize(8192);
  Serial.begin(BAUD);
  pinMode(TOUCH_IRQ, INPUT);
  tft.init();
  tft.setRotation(0);
  TJpgDec.setSwapBytes(true);
  TJpgDec.setJpgScale(1);
  TJpgDec.setCallback(drawBlock);
  BG = tft.color565(7, 9, 13);
  FG = tft.color565(240, 243, 248);
  MUTED = tft.color565(118, 127, 143);
  FAINT = tft.color565(36, 42, 52);
  tft.fillScreen(BG);
  // largest first, while memory is in one piece
  ready = halo.createSprite(HALO, HALO) && label.createSprite(W, 45) && header.createSprite(W, 30)
          && stats.createSprite(W, 33) && vitals.createSprite(W, VITALS_H);
  if (!ready) {
    tft.setTextColor(FG, BG);
    tft.drawString("display memory error", 20, 150, 2);
  }
}

void loop() {
  unsigned long now = millis();
  readSerial();
  if (linked && millis() - lastGood > SIGNAL_TIMEOUT_MS) {
    linked = false;
    data = Data();
  }
  if (now - lastAck >= 2000) {
    lastAck = now;
    Serial.printf("ACK|%d|%ld|%u|%s|%d|%ld\n", FW_VERSION, goodLines, ESP.getFreeHeap(),
                  ready ? data.state.c_str() : "NOMEM", digitalRead(TOUCH_IRQ), pictures);
  }
  readTouch(now);
  if (!ready) { delay(50); return; }
  if (linked && data.state == "SCAN") { cameraScreen(); delay(2); return; }
  if (camMode) leaveCameraScreen();
  drawHeader();
  drawHalo(now);
  readSerial();
  drawLabel();
  drawVitals(millis());
  drawStats();
  delay(8);
}
