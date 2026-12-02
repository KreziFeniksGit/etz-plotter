// Servo bench test: type an angle (0..180) in the serial monitor and the MG996R goes there.
// Signal on GPIO41 (the same pin as the plotter, wiring.md). Uses our SlewServo lib (firmware/lib) with a speed limit.
// No pulse is sent until the first command (the servo stays limp, we do not know where it is).
//
// SAFETY: on the wrist module the parallelogram only has about 25 deg of travel (face 5..40 mm, docs/bringup.md 6).
// Test the servo loose (horn only) first. With the arms on, set 'limit' to a small range round 90 first.
#include <Arduino.h>
#include <SlewServo.h>

constexpr int PIN_SERVO = 41;

SlewServo servo;
float us0 = 500, us180 = 2500;     // pulse at 0 and at 180 deg (MG996R clones: about 500..2500, check yours)
float lo = 0, hi = 180;            // allowed angle range
float degPerSec = 60;              // speed limit (0 = as fast as the servo can)
float lastDeg = NAN;
String line;

uint16_t toUs(float deg) { return (uint16_t)lroundf(us0 + (us180 - us0) * deg / 180.0f); }
float toDeg(float us) { return (us - us0) * 180.0f / (us180 - us0); }

void help() {
  Serial.print(
    "\r\nServo test (GPIO41). Commands:\r\n"
    "  90            go to 90 deg (any number, decimals ok)\r\n"
    "  us 1500       go to a raw pulse in us (500..2500)\r\n"
    "  off           stop the pulses: servo goes limp\r\n"
    "  speed 60      speed limit in deg/s (0 = full speed)\r\n"
    "  limit 60 120  allowed angle range (now ");
  Serial.printf("%.0f..%.0f)\r\n", lo, hi);
  Serial.printf("  cal 500 2500  pulse at 0 and at 180 deg (now %.0f / %.0f us)\r\n", us0, us180);
  Serial.print("  ?             this help\r\n\r\n");
}

uint16_t rateUs() {
  float r = degPerSec <= 0 ? 20000.0f : degPerSec * fabsf(us180 - us0) / 180.0f;
  return (uint16_t)constrain(r, 1.0f, 20000.0f);
}

void goUs(float us) {
  uint16_t lim0 = toUs(lo), lim1 = toUs(hi);
  uint16_t a = min(lim0, lim1), b = max(lim0, lim1);
  uint16_t used = servo.set((uint16_t)constrain(us, 500.0f, 2500.0f), max<uint16_t>(a, 500), min<uint16_t>(b, 2500), rateUs());
  lastDeg = toDeg(used);
  Serial.printf("-> %.1f deg (%u us)%s\r\n", lastDeg, used, fabsf(used - us) > 1 ? "  [clamped to the limit]" : "");
}

void handle(String s) {
  s.trim();
  if (s.length() == 0) return;
  String cmd = s, arg1, arg2;
  int sp = s.indexOf(' ');
  if (sp > 0) {
    cmd = s.substring(0, sp);
    String rest = s.substring(sp + 1); rest.trim();
    int sp2 = rest.indexOf(' ');
    arg1 = sp2 > 0 ? rest.substring(0, sp2) : rest;
    arg2 = sp2 > 0 ? rest.substring(sp2 + 1) : "";
    arg2.trim();
  }
  cmd.toLowerCase();
  if (cmd == "?" || cmd == "help") { help(); return; }
  if (cmd == "off") { servo.off(); lastDeg = NAN; Serial.print("servo off (limp)\r\n"); return; }
  if (cmd == "us") {
    if (arg1.length() == 0) { Serial.print("usage: us 1500\r\n"); return; }
    goUs(arg1.toFloat()); return;
  }
  if (cmd == "speed") {
    if (arg1.length() == 0) { Serial.printf("speed %.0f deg/s\r\n", degPerSec); return; }
    degPerSec = max(0.0f, arg1.toFloat());
    Serial.printf("speed %.0f deg/s%s\r\n", degPerSec, degPerSec == 0 ? " (full)" : "");
    return;
  }
  if (cmd == "limit") {
    if (arg2.length() == 0) { Serial.printf("limit %.0f..%.0f deg (usage: limit 60 120)\r\n", lo, hi); return; }
    float a = constrain(arg1.toFloat(), 0.0f, 180.0f), b = constrain(arg2.toFloat(), 0.0f, 180.0f);
    lo = min(a, b); hi = max(a, b);
    Serial.printf("limit %.0f..%.0f deg\r\n", lo, hi);
    return;
  }
  if (cmd == "cal") {
    if (arg2.length() == 0) { Serial.printf("cal %.0f %.0f (usage: cal <us at 0> <us at 180>)\r\n", us0, us180); return; }
    float a = arg1.toFloat(), b = arg2.toFloat();
    if (a < 500 || a > 2500 || b < 500 || b > 2500 || fabsf(a - b) < 100) { Serial.print("err: both 500..2500, at least 100 apart\r\n"); return; }
    us0 = a; us180 = b;
    Serial.printf("cal: 0 deg = %.0f us, 180 deg = %.0f us\r\n", us0, us180);
    return;
  }
  // a plain number = angle
  char c = cmd[0];
  if (isdigit(c) || c == '-' || c == '.') {
    float deg = s.toFloat();
    if (deg < lo || deg > hi) {
      Serial.printf("%.1f deg is outside the limit %.0f..%.0f\r\n", deg, lo, hi);
      deg = constrain(deg, lo, hi);
    }
    goUs(toUs(deg));
    return;
  }
  Serial.printf("unknown: '%s' (type ? for help)\r\n", s.c_str());
}

void setup() {
  Serial.begin(115200);
  delay(300);
  if (!servo.begin(PIN_SERVO)) Serial.print("err: servo PWM did not start\r\n");
  help();
  Serial.print("servo limp until the first command\r\n");
}

void loop() {
  if (servo.update()) Serial.printf("done: %.1f deg (%u us)\r\n", lastDeg, servo.us());
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\r' || c == '\n') { handle(line); line = ""; }
    else if (line.length() < 60) line += c;
  }
}
