// ETZ plotter firmware v5 - three steppers (X, Y, wrist) through TMC2209 drivers, servo lift, magnet, homing, mm units,
// start button, red LED, battery guard and a move queue; for the bench and the laptop app.
// No outside libraries: only the Arduino core and our own libraries in lib/:
//   Tmc2209   - driver setup and status over the single-wire UART
//   StepGen   - step pulses from a timer interrupt, trapezoid or S-curve, coordinated XY lines
//   Console   - line editor (echo, Backspace) and command splitter
//   Settings  - settings profiles kept in flash (NVS)
//   BlackBox  - last 64 events, survive a crash restart (copied to flash after a crash)
//   Guard     - motor heat model and crash (stall) detector
//   SlewServo - lift servo pulse with a speed limit;  Magnet - peak-and-hold PWM with an on-time guard
//   MoveQueue - command lines run one after another;  Inputs - button debounce, moving average
// Protection that always runs (service()): heat guard, crash detection, idle switch-off, laptop watchdog,
// battery guard, magnet on-time guard.
// Protocol (used by laptop/esp_dashboard.py): typed commands, replies "ok ..." / "err ...", events "event ...",
// "echo 0" + "stream <ms>" + "json" status lines, "wd <ms>" + "ping" watchdog (motors stop if the laptop goes quiet).
// Wi-Fi and Bluetooth are never started (competition rule): there is no WiFi / BLE code anywhere.
#include <Arduino.h>
#include <Tmc2209.h>
#include <StepGen.h>
#include <Console.h>
#include <Settings.h>
#include <BlackBox.h>
#include <Guard.h>
#include <SlewServo.h>
#include <Magnet.h>
#include <MoveQueue.h>
#include <Inputs.h>
#include "pins.h"

// ---------------------------------------------------------------- fixed settings
constexpr float R_SENSE = 0.11f;          // BIGTREETECH TMC2209 V1.3 sense resistor (ohm)
constexpr uint16_t MICROSTEPS = 16;
constexpr int STEPS_PER_REV = 200 * MICROSTEPS;   // 1.8 deg motors
constexpr uint32_t TELEMETRY_MS = 100;    // one driver status read every 100 ms while nothing moves
constexpr uint32_t LOAD_MS = 5;           // one load (StallGuard) read every 5 ms while moving: crash detection
constexpr float AMBIENT_C = 25.0f;        // room temperature for the motor heat model
constexpr float VBAT_SCALE = (100.0f + 15.0f) / 15.0f;   // battery divider 100 k / 15 k (wiring.md)
constexpr float VBAT_NONE = 5.0f;         // below this no battery is connected (USB only): battery guard not used
constexpr uint32_t VBAT_MS = 100;         // one battery reading every 100 ms, averaged over ~8 (EMA)

// ---------------------------------------------------------------- settings kept in flash (profiles)
struct Cfg {
  uint32_t magic, size;
  struct Ax { uint32_t spd, acc; uint16_t jerk, mA, ratedmA, tau; uint8_t inv, hold, crashPct, pad; } ax[3];
  uint32_t idleS;
  uint8_t warnC, limitC, pad[2];
  // v5 (all float so the "set" command can change any of them)
  float spm[3];                    // X, Y steps per mm; wrist steps per degree
  float minMm[2], maxMm[2];        // X, Y soft limits (used after homing)
  float homeOff[2], homeDir[2];    // position given to the switch point (mm); direction to the switch (-1 / +1)
  float homeFast, homeSlow, homeBack, homeTimeS;   // mm/s search, mm/s touch, mm back off, s for one axis
  float servoMin, servoMax, servoSlew;             // us, us, us per second
  float magHold, magKickMs, magMaxS;               // %, ms at 100 %, s on-time guard (0 = off)
  float batLow, batStop;                           // V (0 = off)
  float wristTurn;                                 // deg either side of the mark the wrist may go (magnet leads coil)
  // new fields go at the END only: a profile saved by older firmware loads, and the new fields keep their defaults
  float magV;                      // magnet rated volts (NK25/11: 12) on the battery: hold duty x magV / battery V; 0 = no scaling
  // 2 Dec: homing without switches (the motor feels the end stop through its load reading, StallGuard)
  float homeSg[2];                 // X, Y: 0 = home on the switch, 1 = home on the end stop (stall)
  float homeSgSpd, homeSgCur, homeSgPct;   // stall search mm/s, motor current % during it, trip at % of the normal load
};
constexpr uint32_t CFG_MAGIC = 0xE7202605;
// motors (wiring.md section 4): X/Y StepperOnline 17HS16-2004S1 rated 2.0 A, wrist 17HS4023S rated 0.7 A.
// tau = thermal time constant in s (VERIFY: not in the datasheets, typical NEMA17 10-15 min, pancake less)
// 80 steps/mm = GT2 belt on 20-tooth pulleys (40 mm per turn) at 3200 microsteps per turn; wrist direct, 3200 per 360 deg.
// Soft limits X 0..165, Y 0..336 = the modelled travel (PXB 287..452 since model v2.17, PYC 40..376), switch at the 0 end: VERIFY
// once built (where the switch really triggers, which end, any overtravel).
const Cfg DEFAULTS = {CFG_MAGIC, sizeof(Cfg), {
  {8200, 40000, 20, 900, 2000, 900, 0, 50, 30, 0},     // X, Y: speed / accel / jerk measured on the plotter (4 Dec,
  {8200, 40000, 20, 900, 2000, 900, 0, 50, 30, 0},     // laptop machine_cal.json): 102 mm/s, above the ETZ 100 mm/s
  {3200, 6400, 0, 600, 700, 600, 0, 50, 30, 0}},
  60, 70, 90, {0, 0},
  {80.0f, 80.0f, 3200.0f / 360.0f},
  {0.0f, 0.0f}, {165.0f, 336.0f},
  {0.0f, 0.0f}, {-1.0f, -1.0f},
  25.0f, 2.0f, 3.0f, 25.0f,
  500.0f, 2500.0f, 1500.0f,
  100.0f, 300.0f, 30.0f,
  14.8f, 14.0f,
  360.0f,
  12.0f,
  {0.0f, 0.0f}, 40.0f, 60.0f, 65.0f};   // homesgpct 65: at 50 the end stop was missed once (4 Dec)
Cfg cfg = DEFAULTS;
char profileName[16] = "defaults";

struct Axis {
  const char *name;
  uint8_t addr;            // UART address set by MS1/MS2 on the driver board: X 0, Y 2, wrist 3
  Tmc2209 drv;
  StepAxis mot;
  uint8_t stepPin, dirPin;
  Cfg::Ax *c = nullptr;    // this motor's settings
  HeatModel heat;
  CrashDetector crash;
  bool ok = false;         // driver answers over UART
  bool sleeping = false;   // turned off by the idle timer or after cooling: wakes by itself on the next move
  bool warm = false, hot = false;   // heat guard state
  bool lost = false;       // position not trusted any more (crash, driver off by hand): home before real work
  bool homed = false;      // found its home switch since the position was last lost: soft limits apply
  bool otpwSeen = false;
  uint8_t misses = 0;      // status reads in a row with no answer (one bad read on the shared wire is not "off")
  uint32_t writeFailsSeen = 0;   // driver writes that never arrived, already reported
  uint32_t lastActive = 0, drvStatus = 0, lastLoad = 0;
  uint16_t sg = 0;
  Axis(const char *n, uint8_t a, uint8_t step, uint8_t dir)
    : name(n), addr(a), drv(Serial2, a, R_SENSE), mot(step, dir), stepPin(step), dirPin(dir) {}
  float temp() const { return heat.temp(AMBIENT_C); }
};

Axis axes[3] = {
  {"x", 0, PIN_X_STEP, PIN_X_DIR},
  {"y", 2, PIN_Y_STEP, PIN_Y_DIR},
  {"w", 3, PIN_W_STEP, PIN_W_DIR},
};
Axis &AX = axes[0], &AY = axes[1], &AW = axes[2];

SlewServo lift;                            // MG996R parallelogram lift
Magnet magnet;
MoveQueue queue;
bool qRunning = false;
uint16_t qDone = 0;
uint32_t qWaitUntil = 0;
bool ledRed = false;
Debounce startBtn(30);
Debounce stopSense(100);                   // drive bus sense (GPIO42): LOW for 100 ms = drive power cut
bool driveOff = false;                     // "drive power off" reported, "drive power on" not yet
Ema vbatAvg(8);
uint8_t vbatN = 0, batState = 0;           // readings since a battery appeared; 0 ok, 1 low, 2 stop (moves refused)

Console con(Serial);
uint32_t streamMs = 0, lastStream = 0;     // automatic json status lines
uint32_t wdMs = 0, lastCmd = 0;            // laptop watchdog
bool wdTripped = false;
uint32_t loopHz = 0, loopCount = 0, loopT0 = 0;
const char *busy = nullptr;                // name of the long command running (self-test, tune ...), else nullptr
bool abortReq = false;                     // "stop" / watchdog / crash during a long command
uint32_t crashes = 0;

// ---------------------------------------------------------------- small helpers
void event(const char *fmt, ...) {         // "event ..." line for the laptop + the black box
  char b[120];
  va_list ap; va_start(ap, fmt); vsnprintf(b, sizeof b, fmt, ap); va_end(ap);
  Serial.printf("event %s\r\n", b);
  BlackBox::add("%s", b);
}

Axis *findAxis(const char *s) {
  for (auto &a : axes) if (strcmp(s, a.name) == 0) return &a;
  return nullptr;
}

bool anyMoving() { for (auto &a : axes) if (a.mot.running()) return true; return false; }
void stopAll() { for (auto &a : axes) a.mot.stop(); }           // decelerate to a stop
void haltAll() { for (auto &a : axes) a.mot.halt(); }           // stop at once
void loseAxis(Axis &a) { a.lost = true; a.homed = false; }      // position not trusted: home again

void queueStop() {                          // stop / crash / watchdog / heat / battery: the rest of the queue is dropped
  if (!qRunning && !queue.size()) return;
  qRunning = false; queue.clear(); qWaitUntil = 0;
  event("q stopped");
}

// a number argument that must be there and be a number: else "err <usage>" and false. Before (5 Dec) a missing or
// mistyped number read as 0: "gomm y" drove Y to 0 mm, "cur x" set 100 mA, "heat limits" set 40 / 45 C.
bool needNum(uint8_t i, float &v, const char *usage) {
  if (con.num(i, v)) return true;
  con.reply("err %s", usage);
  return false;
}
bool needInt(uint8_t i, long &v, const char *usage) {
  if (con.inum(i, v)) return true;
  con.reply("err %s", usage);
  return false;
}

// axis units: X, Y in mm, wrist in degrees
int axisIndex(const Axis &a) { return &a - axes; }
int32_t toSteps(const Axis &a, float units) { return lroundf(units * cfg.spm[axisIndex(a)]); }
float toUnits(const Axis &a, int32_t steps) { return steps / cfg.spm[axisIndex(a)]; }

// soft limits (X, Y, only once homed): false + "err limit x" when the target is outside
bool limitOk(Axis &a, int32_t target) {
  int i = axisIndex(a);
  if (i > 1 || !a.homed) return true;
  float mm = toUnits(a, target);
  if (mm >= cfg.minMm[i] - 0.001f && mm <= cfg.maxMm[i] + 0.001f) return true;
  con.reply("err limit %s", a.name);
  return false;
}

float batteryVolts() { return analogReadMilliVolts(PIN_VBAT_SENSE) * VBAT_SCALE / 1000.0f; }
bool drivePowerOn() { return digitalRead(PIN_STOP_SENSE) == HIGH; }

const char *resetReason() {
  switch (esp_reset_reason()) {
    case ESP_RST_POWERON: return "power on";
    case ESP_RST_SW: return "software restart";
    case ESP_RST_PANIC: return "CRASH (panic)";
    case ESP_RST_INT_WDT: case ESP_RST_TASK_WDT: case ESP_RST_WDT: return "CRASH (watchdog)";
    case ESP_RST_BROWNOUT: return "BROWNOUT (supply voltage dipped)";
    case ESP_RST_EXT: return "reset pin / USB";
    default: return "other";
  }
}
bool crashedLastTime() {
  esp_reset_reason_t r = esp_reset_reason();
  return r == ESP_RST_PANIC || r == ESP_RST_INT_WDT || r == ESP_RST_TASK_WDT || r == ESP_RST_WDT || r == ESP_RST_BROWNOUT;
}

// ---------------------------------------------------------------- settings -> hardware
void applyAxis(Axis &a) {
  Cfg::Ax &c = *a.c;
  a.mot.setMaxSpeed(c.spd);
  a.mot.setAccel(c.acc);
  a.mot.setJerk(c.jerk);
  if (!a.mot.running() && a.mot.inverted() != (bool)c.inv) a.mot.setInvert(c.inv);
  a.heat.setup(c.ratedmA, c.tau);
  a.crash.pct = c.crashPct;
  if (a.ok) {
    a.drv.setCurrent(c.mA);
    a.drv.setHoldPercent(a.warm ? min<uint8_t>(c.hold, 20) : c.hold);
  }
}
void applyAll() { for (auto &a : axes) applyAxis(a); }

bool loadProfile(const char *name) {
  Cfg c = DEFAULTS;                // an older (shorter) profile keeps the defaults of the fields added after it
  size_t n = Settings::loadUpTo(name, &c, sizeof c);
  if (n < offsetof(Cfg, magV) || c.magic != CFG_MAGIC || c.size != n) return false;
  c.size = sizeof c;
  cfg = c;
  strlcpy(profileName, name, sizeof profileName);
  applyAll();
  return true;
}

// ---------------------------------------------------------------- the ESP32 itself
void printMem() {
  Serial.printf("  RAM free %lu bytes of %lu (lowest so far %lu), biggest block %lu\r\n",
                (unsigned long)ESP.getFreeHeap(), (unsigned long)ESP.getHeapSize(),
                (unsigned long)ESP.getMinFreeHeap(), (unsigned long)ESP.getMaxAllocHeap());
  Serial.printf("  PSRAM free %lu bytes of %lu\r\n", (unsigned long)ESP.getFreePsram(), (unsigned long)ESP.getPsramSize());
  Serial.printf("  loop() stack never used: %lu bytes\r\n", (unsigned long)uxTaskGetStackHighWaterMark(nullptr));
  Serial.printf("  flash %lu MB, program %lu kB, CPU %lu MHz, chip %.1f C\r\n",
                (unsigned long)(ESP.getFlashChipSize() >> 20), (unsigned long)(ESP.getSketchSize() >> 10),
                (unsigned long)ESP.getCpuFreqMHz(), temperatureRead());
  Serial.printf("  up %lu s, loop %lu passes/s, boot no. %lu, last reset: %s\r\n", (unsigned long)(millis() / 1000),
                (unsigned long)loopHz, (unsigned long)BlackBox::boots(), resetReason());
}

// ---------------------------------------------------------------- drivers
// The drivers lose their settings when the drive power goes off (battery, stop button) and wake up on their
// defaults. So when a driver starts answering again, or says it was reset (GSTAT bit 0), it is set up again.
void readTelemetry(Axis &a) {
  // One missed read is a glitch on the shared UART wire (seen on 4 Dec: "no answer" then "answered" 0.3 s later,
  // and the laptop aborted the scan). Only 3 misses in a row (about 1 s) count as "drive power off".
  bool was = a.ok;
  if (a.drv.version() != 0x21) {
    if (a.misses < 255) a.misses++;
    if (was && a.misses >= 3) { a.ok = false; event("driver %s: no answer (drive power off?)", a.name); }
    return;
  }
  a.misses = 0;
  a.ok = true;
  uint32_t gstat = 0;
  if (!was || (a.drv.readReg(Tmc2209::GSTAT, gstat) && (gstat & 1))) {
    bool on = a.drv.enabled();
    a.ok = a.drv.begin(a.c->mA, MICROSTEPS);
    applyAxis(a);
    if (!on) a.drv.enable(false);           // keep "off" / "sleeping"
    event("driver %s: answered, configured", a.name);
  }
  if (a.drv.writeFails() != a.writeFailsSeen) {     // a setting (current, on/off, ...) may be wrong: send them all again
    a.writeFailsSeen = a.drv.writeFails();
    event("driver %s: a setting did not arrive after 3 tries - sent all again (UART wire?)", a.name);
    bool on = a.drv.enabled();
    a.drv.begin(a.c->mA, MICROSTEPS);
    applyAxis(a);
    if (!on) a.drv.enable(false);
    a.writeFailsSeen = a.drv.writeFails();
  }
  a.drv.readStatus(a.drvStatus);
  a.drv.readLoad(a.sg);
  if ((a.drvStatus & 1) && !a.otpwSeen) { a.otpwSeen = true; event("driver %s chip hot (pre-warning)", a.name); }
  if (!(a.drvStatus & 1)) a.otpwSeen = false;
}

// ---------------------------------------------------------------- moves
// every move goes through here: refuses a motor that is too hot, wakes a sleeping one, arms the crash detector
bool prepMove(Axis &a) {
  if (batState == 2) { con.reply("err battery"); return false; }
  if (a.hot) {
    con.reply("err %s too hot (about %.0f C) - wait until it cools below %u C", a.name, a.temp(), cfg.warnC - 5);
    return false;
  }
  a.lastActive = millis();
  if (a.sleeping) {
    a.drv.enable(true); a.sleeping = false;
    delay(5);                                  // coils back on before the first step
    event("idle %s: driver back on", a.name);
  }
  a.crash.startMove();
  return true;
}

void onCrash(Axis &a) {
  uint32_t v = a.mot.speed(), top = a.mot.topSpeed();   // read before the halt (it zeroes the speed)
  haltAll();
  loseAxis(a); crashes++;
  if (busy) abortReq = true;
  // the reason first, then "q stopped": the laptop acts on the first event it sees (5 Dec: run.py saw only
  // "q stopped", so after a real crash it parked without homing again)
  event("CRASH %s: load %u (normal %u) at %lu steps/s (move top %lu), pos %ld - all motors stopped, position not trusted",
        a.name, a.sg, a.crash.average(), (unsigned long)v, (unsigned long)top, (long)a.mot.position());
  queueStop();
}

// straight XY line: both axes get the same speed profile shape, so they start and arrive together
bool lineTo(int32_t x, int32_t y) {
  if (!prepMove(AX) || !prepMove(AY)) return false;
  float dx = fabsf((float)(x - AX.mot.position())), dy = fabsf((float)(y - AY.mot.position()));
  float L = sqrtf(dx * dx + dy * dy);
  if (L < 1) return true;
  float ux = dx / L, uy = dy / L;
  float V = 1e9f, A = 1e9f;                  // path speed / accel that keeps each axis within its own limits
  if (ux > 0.001f) { V = min(V, AX.c->spd / ux); A = min(A, AX.c->acc / ux); }
  if (uy > 0.001f) { V = min(V, AY.c->spd / uy); A = min(A, AY.c->acc / uy); }
  uint32_t jerk = max(AX.c->jerk, AY.c->jerk);
  StepAxis::lock();                          // both start in the same interrupt tick
  AX.mot.moveWith(x, max(1.0f, V * ux), max(1.0f, A * ux), jerk);
  AY.mot.moveWith(y, max(1.0f, V * uy), max(1.0f, A * uy), jerk);
  StepAxis::unlock();
  return true;
}

// ---------------------------------------------------------------- always-running protection
void heatGuard(float dt) {
  for (auto &a : axes) {
    float mA = !a.drv.enabled() ? 0 : a.mot.running() ? a.c->mA : a.c->mA * a.drv.holdPercent() / 100.0f;
    a.heat.update(mA, dt);
    float t = a.temp();
    if (t >= cfg.limitC && !a.hot) {
      a.hot = true;
      a.mot.halt(); a.drv.enable(false);
      if (busy) abortReq = true;
      event("HOT %s: about %.0f C - driver off until it cools", a.name, t);
      queueStop();
    } else if (t >= cfg.warnC && !a.warm) {
      a.warm = true;
      a.drv.setHoldPercent(min<uint8_t>(a.c->hold, 20));
      event("warm %s: about %.0f C - standing current lowered to 20%%", a.name, t);
    }
    if (a.hot && t < cfg.warnC - 5) {
      a.hot = false; a.sleeping = true;        // driver comes back on with the next move
      event("cooled %s: about %.0f C - can move again", a.name, t);
    }
    if (a.warm && t < cfg.warnC - 10) {
      a.warm = false;
      a.drv.setHoldPercent(a.c->hold);
    }
  }
}

// battery: the average of the last ~8 readings (100 ms apart) against two thresholds. The divider sits before the
// stop button, so pressing stop does not look like a flat battery. Below VBAT_NONE no battery is connected
// (bench on USB): nothing is refused, and the average starts again when one appears (no false "stop" while it rises).
// magnet hold duty: the 12 V magnet runs straight from the battery (14..16.8 V) through the PWM MOSFET. At 20 kHz the
// coil smooths the current, so duty x battery V acts as the coil voltage: scale so 100 % hold = magV on the coil.
// The kick stays at 100 % (up to 1.4x rated volts for a fraction of a second: normal over-drive for a pick).
uint8_t magHoldPct() {
  float v = vbatAvg.value();
  if (cfg.magV <= 0 || vbatN < 8 || v <= cfg.magV) return (uint8_t)cfg.magHold;
  return (uint8_t)lroundf(cfg.magHold * cfg.magV / v);
}

void batteryGuard() {
  float raw = batteryVolts();
  if (raw < VBAT_NONE) { vbatAvg.reset(); vbatN = 0; batState = 0; return; }
  float v = vbatAvg.add(raw);
  if (vbatN < 8) { vbatN++; return; }
  if (batState == 0 && cfg.batLow > 0 && v < cfg.batLow) { batState = 1; event("battery low (%.2f V)", v); }
  if (batState < 2 && cfg.batStop > 0 && v < cfg.batStop) {
    batState = 2;
    stopAll();
    if (busy) abortReq = true;
    event("battery stop (%.2f V)", v);
    queueStop();
  }
  if (batState && v > max(cfg.batLow, cfg.batStop) + 0.3f) { batState = 0; event("battery ok (%.2f V)", v); }
}

// stop button / drive bus: with the drive power cut the drivers stop driving, the motors turn freely, and the step
// counts no longer say where the carriages are. Before (until 5 Dec) the firmware went on as if nothing happened:
// the queue kept running and the positions stayed "trusted". Now: everything stops, the queue is dropped and every
// axis is marked not trusted (zero / home again). The sense is a digital pin on a 100k/22k divider: 14 V reads
// 2.52 V, just above the ESP32-S3's HIGH level (2.48 V), so with a low battery a sagging bus can read LOW with the
// button untouched. The battery divider sits before the button, so it still shows the battery when stop is pressed:
// only a LOW sense with the battery above 14.5 V counts (a low battery is the battery guard's job).
void driveGuard() {
  if (!stopSense.update(digitalRead(PIN_STOP_SENSE))) return;
  if (stopSense.level() == HIGH) {
    if (driveOff) { driveOff = false; event("drive power on"); }
    return;
  }
  float v = batteryVolts();
  if (v < 14.5f || driveOff) return;
  driveOff = true;
  haltAll();
  for (auto &a : axes) loseAxis(a);
  if (busy) abortReq = true;
  event("drive power off (stop button?), battery %.1f V: motors stopped, positions not trusted (zero / home again)", v);
  queueStop();
}

uint8_t telemetryNext = 0, loadNext = 0;
uint32_t lastTelemetry = 0, lastLoad = 0, lastHeat = 0, lastVbat = 0;
void printJson();

void service() {
  uint32_t now = millis();
  loopCount++;
  if (now - loopT0 >= 1000) { loopHz = loopCount * 1000 / (now - loopT0); loopCount = 0; loopT0 = now; }
  if (anyMoving()) {
    if (now - lastLoad >= LOAD_MS) {                 // crash detection: load of the moving motors, one per call
      lastLoad = now;
      for (int k = 0; k < 3; k++) {
        Axis &a = axes[(loadNext + k) % 3];
        if (!a.mot.running() || !a.ok) continue;
        loadNext = (loadNext + k + 1) % 3;
        if (a.drv.readLoad(a.sg) && a.crash.sample(a.sg, a.mot.speed(), a.mot.topSpeed())) onCrash(a);
        break;
      }
    }
  } else if (now - lastTelemetry >= TELEMETRY_MS) {
    lastTelemetry = now;
    readTelemetry(axes[telemetryNext]);
    telemetryNext = (telemetryNext + 1) % 3;
  }
  if (now - lastHeat >= 100) { heatGuard((now - lastHeat) / 1000.0f); lastHeat = now; }
  for (auto &a : axes) {                             // idle timer
    if (a.mot.running()) a.lastActive = now;
    else if (cfg.idleS && a.drv.enabled() && !a.sleeping && now - a.lastActive > cfg.idleS * 1000UL) {
      a.drv.enable(false); a.sleeping = true;
      event("idle %s: not used for %lu s, driver off", a.name, (unsigned long)cfg.idleS);
    }
  }
  if (lift.update()) Serial.print("event servo done\r\n");      // routine: not in the black box
  if (magnet.update()) event("magnet timeout");
  if (startBtn.update(digitalRead(PIN_START)) && startBtn.level() == LOW) event("start");
  driveGuard();
  if (now - lastVbat >= VBAT_MS) { lastVbat = now; batteryGuard(); magnet.setHold(magHoldPct()); }
  if (streamMs && now - lastStream >= streamMs) { lastStream = now; printJson(); }
  if (wdMs && !wdTripped && now - lastCmd > wdMs) {  // laptop silent: stop everything
    stopAll(); wdTripped = true;
    if (busy) abortReq = true;
    event("watchdog: no ping, motors stopped");
    queueStop();
  }
}

// while a long command runs: answer ping / json, "stop" aborts, everything else is refused
void busyPoll() {
  if (!con.poll()) return;
  lastCmd = millis();
  bool wasErr = con.lastWasErr();             // a queued long command (home) keeps its own err / ok result
  if (con.is(0, "ping")) { wdTripped = false; con.reply("pong"); }
  else if (con.is(0, "json")) printJson();
  else if (con.is(0, "stop")) { stopAll(); abortReq = true; queueStop(); con.reply("ok stop"); }
  else con.reply("err busy (%s) - send stop to abort", busy);
  con.setErr(wasErr);
}

bool waitMoves() {                            // false = aborted (stop, watchdog, crash, heat)
  while (anyMoving()) { service(); busyPoll(); if (abortReq) { stopAll(); break; } }
  while (anyMoving()) { service(); busyPoll(); }
  return !abortReq;
}
bool waitMs(uint32_t ms) {
  uint32_t t = millis();
  while (millis() - t < ms) { service(); busyPoll(); }
  return !abortReq;
}

// ---------------------------------------------------------------- status output
void printJson() {
  Serial.printf("{\"t\":%lu,\"wd\":%lu,\"wdtrip\":%d,\"idle\":%lu,\"heap\":%lu,\"heapmin\":%lu,\"heapsize\":%lu,"
                "\"loop\":%lu,\"ctemp\":%.1f,\"vbat\":%.2f,\"drive\":%d,\"busy\":\"%s\",\"prof\":\"%s\",\"crashes\":%lu,"
                "\"warn\":%u,\"limit\":%u,\"vbatavg\":%.2f,\"bat\":%u,\"servo\":%u,\"mag\":%d,\"led\":%d,"
                "\"qlen\":%u,\"qrun\":%d,\"ax\":[",
                (unsigned long)millis(), (unsigned long)wdMs, wdTripped ? 1 : 0, (unsigned long)cfg.idleS * 1000UL,
                (unsigned long)ESP.getFreeHeap(), (unsigned long)ESP.getMinFreeHeap(), (unsigned long)ESP.getHeapSize(),
                (unsigned long)loopHz, temperatureRead(), batteryVolts(), drivePowerOn() ? 1 : 0, busy ? busy : "",
                profileName, (unsigned long)crashes, cfg.warnC, cfg.limitC, vbatAvg.value(), batState, lift.us(),
                magnet.isOn() ? 1 : 0, ledRed ? 1 : 0, queue.size(), qRunning ? 1 : 0);
  for (int i = 0; i < 3; i++) {
    Axis &a = axes[i];
    uint32_t s = a.drvStatus;
    int temp = (s & (1UL << 11)) ? 157 : (s & (1UL << 10)) ? 150 : (s & (1UL << 9)) ? 143 : (s & (1UL << 8)) ? 120 : 0;
    Serial.printf("%s{\"n\":\"%s\",\"pos\":%ld,\"tgt\":%ld,\"run\":%d,\"ok\":%d,\"on\":%d,\"mA\":%u,\"inv\":%d,\"sleep\":%d,"
                  "\"spd\":%lu,\"acc\":%lu,\"jerk\":%u,\"v\":%lu,\"hold\":%u,\"mt\":%.1f,\"warm\":%d,\"hot\":%d,\"lost\":%d,"
                  "\"cpct\":%u,\"sgavg\":%u,\"homed\":%d,"
                  "\"sg\":%u,\"cs\":%lu,\"otpw\":%d,\"ot\":%d,\"s2g\":%d,\"ol\":%d,\"temp\":%d}",
                  i ? "," : "", a.name, (long)a.mot.position(), (long)a.mot.target(), a.mot.running() ? 1 : 0,
                  a.ok ? 1 : 0, a.drv.enabled() ? 1 : 0, a.c->mA, a.mot.inverted() ? 1 : 0, a.sleeping ? 1 : 0,
                  (unsigned long)a.c->spd, (unsigned long)a.c->acc, a.c->jerk, (unsigned long)a.mot.speed(),
                  a.drv.holdPercent(), a.temp(), a.warm ? 1 : 0, a.hot ? 1 : 0, a.lost ? 1 : 0,
                  a.c->crashPct, a.crash.average(), a.homed ? 1 : 0,
                  a.sg, (unsigned long)((s >> 16) & 0x1F), (s & 1) ? 1 : 0, (s & 2) ? 1 : 0,
                  (s & (3UL << 2)) ? 1 : 0, (s & (3UL << 6)) ? 1 : 0, temp);
  }
  Serial.print("]}\r\n");
}

void printStatus(Axis &a) {
  readTelemetry(a);
  Serial.printf("[%s] addr %u  %s", a.name, a.addr, a.ok ? "OK" : "NO ANSWER");
  if (a.ok) {
    uint32_t ds = a.drvStatus;
    Serial.printf("  %u mA (hold %u%%)  on %s  load %u  %s%s%s%s", a.c->mA, a.drv.holdPercent(),
                  a.drv.enabled() ? "yes" : "no", a.sg,
                  (ds & (1UL << 1)) ? "OVERTEMP " : "", (ds & (1UL << 0)) ? "PRE-WARN " : "",
                  (ds & (3UL << 2)) ? "SHORT-GND " : "", (ds & (3UL << 6)) ? "OPEN-LOAD " : "");
  }
  Serial.printf("\r\n     speed %lu accel %lu jerk %u ms  pos %ld%s  motor ~%.0f C%s%s  crash at %u%%\r\n",
                (unsigned long)a.c->spd, (unsigned long)a.c->acc, a.c->jerk, (long)a.mot.position(),
                a.lost ? " (NOT TRUSTED)" : "", a.temp(), a.hot ? " HOT" : a.warm ? " warm" : "",
                a.sleeping ? "  sleeping" : "", a.c->crashPct);
  Serial.printf("     UART since power-on: %lu reads retried, %lu writes sent again, %lu writes lost\r\n",
                (unsigned long)a.drv.readRetries(), (unsigned long)a.drv.writeRetries(), (unsigned long)a.drv.writeFails());
}

// ---------------------------------------------------------------- checks
void pulses(Axis &a, long n, long us) {       // plain even step pulses from here (no timer, no acceleration)
  digitalWrite(a.dirPin, (n > 0) != a.mot.inverted() ? HIGH : LOW);
  delayMicroseconds(50);
  for (long i = 0; i < labs(n); i++) {
    digitalWrite(a.stepPin, HIGH); delayMicroseconds(5);
    digitalWrite(a.stepPin, LOW);  delayMicroseconds(us);
  }
  a.mot.setInvert(a.mot.inverted());          // put the DIR pin back where StepGen expects it
}

// does the driver see our STEP and DIR pins? (IOIN bit 7 STEP, bit 9 DIR). Returns the number of wrong lines.
int pinCheck(Axis &a, bool print) {
  struct { const char *what; uint8_t pin; int level; uint8_t bit; } t[] = {
    {"STEP high", a.stepPin, HIGH, 7}, {"STEP low ", a.stepPin, LOW, 7},
    {"DIR high ", a.dirPin, HIGH, 9}, {"DIR low  ", a.dirPin, LOW, 9}};
  int wrong = 0;
  for (auto &c : t) {
    digitalWrite(c.pin, c.level); delay(2);
    uint32_t v;
    bool ok = a.drv.readReg(Tmc2209::IOIN, v);
    bool bad = !ok || (((v >> c.bit) & 1) != (c.level == HIGH));
    wrong += bad;
    if (print) Serial.printf("  GPIO%-2u %s -> driver sees %s%s\r\n", c.pin, c.what,
                             ok ? ((v >> c.bit) & 1 ? "HIGH" : "LOW") : "no answer", bad ? "   <-- WRONG" : "");
  }
  a.mot.setInvert(a.mot.inverted());
  return wrong;
}

int fails, warns;
void result(int level, const char *fmt, ...) {   // level 0 PASS, 1 WARN, 2 FAIL
  char b[140];
  va_list ap; va_start(ap, fmt); vsnprintf(b, sizeof b, fmt, ap); va_end(ap);
  Serial.printf("  %s  %s\r\n", level == 0 ? "PASS" : level == 1 ? "WARN" : "FAIL", b);
  if (level == 1) warns++;
  if (level == 2) fails++;
}

// one command that checks everything that can be checked from the board (laptop adds the camera)
void selfTest() {
  fails = warns = 0;
  Serial.print("self-test\r\n");
  float v = batteryVolts();
  bool power = drivePowerOn();
  result(power ? 0 : 2, "drive power (stop button sense): %s", power ? "on" : "OFF - stop button pressed or battery off");
  result(v >= cfg.batLow ? 0 : v >= cfg.batStop ? 1 : 2, "battery %.2f V (4S: full 16.8, stop below %.1f)", v, cfg.batStop);
  result(ESP.getFreeHeap() > 100000 ? 0 : 1, "RAM free %lu bytes", (unsigned long)ESP.getFreeHeap());
  result(temperatureRead() < 65 ? 0 : 1, "ESP32 chip %.0f C", temperatureRead());
  result(crashedLastTime() ? 1 : 0, "last restart: %s%s", resetReason(), crashedLastTime() ? " (see: log crash)" : "");
  for (auto &a : axes) {
    readTelemetry(a);
    if (!a.ok) { result(2, "[%s] driver does not answer on UART address %u", a.name, a.addr); continue; }
    result(0, "[%s] driver answers (address %u)", a.name, a.addr);
    uint32_t g = 0, ch = 0;
    a.drv.readReg(Tmc2209::GCONF, g);
    a.drv.readReg(Tmc2209::CHOPCONF, ch);
    bool cfgOk = (g & 0x1C5) == 0x1C0 && ((ch >> 24) & 0xF) == 4;
    result(cfgOk ? 0 : 2, "[%s] settings arrived (GCONF 0x%03lX, 16 microsteps %s)", a.name, (unsigned long)g,
           ((ch >> 24) & 0xF) == 4 ? "yes" : "NO");
    int wrong = pinCheck(a, false);
    result(wrong ? 2 : 0, "[%s] driver sees STEP and DIR from GPIO %u / %u%s", a.name, a.stepPin, a.dirPin,
           wrong ? " - NO: cable / plug crossed? (pins x)" : "");
    bool wasOn = a.drv.enabled();
    if (!wasOn) { a.drv.enable(true); delay(5); }
    uint32_t m0 = 0, m1 = 0, m2 = 0;
    a.drv.readReg(0x6A, m0); pulses(a, 16, 1500); a.drv.readReg(0x6A, m1);
    pulses(a, -16, 1500); a.drv.readReg(0x6A, m2);
    if (!wasOn) a.drv.enable(false);
    uint32_t d = (m1 - m0) & 1023;
    result((d == 256 || d == 768) && m2 == m0 ? 0 : 2, "[%s] driver counts our steps (16 steps -> %lu of 256, back %s)",
           a.name, (unsigned long)(d == 768 ? 256 : d), m2 == m0 ? "ok" : "WRONG");
    uint32_t s = a.drvStatus;
    if (s & (3UL << 2)) result(2, "[%s] SHORT to ground on a motor wire", a.name);
    if (s & 2) result(2, "[%s] driver OVERHEATED", a.name);
    result(a.temp() < cfg.warnC ? 0 : 1, "[%s] motor about %.0f C (estimate)", a.name, a.temp());
    if (a.lost) result(1, "[%s] position not trusted (crash / off): home it", a.name);
  }
  // NC contacts to GND: a free switch reads LOW, pressed (or a broken wire) reads HIGH
  result(0, "home switches: X %s, Y %s (pressed = at home or broken wire)",
         digitalRead(PIN_X_HOME) ? "PRESSED" : "free", digitalRead(PIN_Y_HOME) ? "PRESSED" : "free");
  result(0, "start button %s, magnet %s, servo %u us", digitalRead(PIN_START) ? "free" : "PRESSED",
         magnet.isOn() ? "on" : "off", lift.us());
  BlackBox::add("selftest: %d fail, %d warn", fails, warns);
  if (fails) con.reply("err selftest FAIL %d, WARN %d", fails, warns);
  else con.reply("ok selftest PASS (%d warnings)", warns);
}

// auto-tune: faster and faster back-and-forth moves until the load reading shows the motor slipping;
// then the same for the acceleration. Uses 70 % of the last good values. The axis needs `dist` steps of room.
void tune(Axis &a, long dist) {
  Cfg::Ax keep = *a.c;
  uint8_t keepPct = a.crash.pct;
  a.crash.pct = 40;
  long start = a.mot.position();
  uint32_t goodSpd = 0, goodAcc = 0;
  bool stalled = false;
  Serial.printf("tune %s: back and forth over %ld steps, speed first (send stop to abort)\r\n", a.name, dist);
  for (uint32_t s = 1600; s <= StepAxis::MAX_SPEED && !abortReq; s += 1600) {
    a.mot.setMaxSpeed(s);
    if (!prepMove(a)) break;
    a.mot.moveTo(start + dist);
    bool ok = waitMoves();
    Serial.printf("  speed %5lu  load normal %3u, lowest %3u  %s\r\n", (unsigned long)s, a.crash.average(),
                  a.crash.minSeen, ok ? "ok" : "SLIPPED / stopped");
    if (!ok) { stalled = true; break; }
    goodSpd = s;
    prepMove(a); a.mot.moveTo(start);
    if (!waitMoves()) { stalled = true; break; }
  }
  bool aborted = abortReq && !stalled;
  abortReq = false;
  a.mot.setMaxSpeed(keep.spd);                // slowly back to the start, whatever happened
  if (a.mot.position() != start) { a.lost = false; prepMove(a); a.mot.moveTo(start); waitMoves(); }
  uint32_t useSpd = goodSpd ? goodSpd * 7 / 10 : keep.spd;
  if (!aborted && goodSpd) {
    Serial.printf("acceleration at speed %lu\r\n", (unsigned long)useSpd);
    a.mot.setMaxSpeed(useSpd);
    for (uint32_t ac = 3200; ac <= 204800 && !abortReq; ac *= 2) {
      a.mot.setAccel(ac);
      prepMove(a); a.mot.moveTo(start + dist);
      bool ok = waitMoves();
      Serial.printf("  accel %6lu  load lowest %3u  %s\r\n", (unsigned long)ac, a.crash.minSeen, ok ? "ok" : "SLIPPED / stopped");
      if (!ok) break;
      goodAcc = ac;
      prepMove(a); a.mot.moveTo(start);
      if (!waitMoves()) break;
    }
    abortReq = false;
    a.mot.setAccel(keep.acc);
    if (a.mot.position() != start) { a.lost = false; prepMove(a); a.mot.moveTo(start); waitMoves(); }
  }
  a.crash.pct = keepPct;
  if (aborted || !goodSpd) {
    *a.c = keep; applyAxis(a);
    con.reply("err tune %s %s - settings unchanged", a.name, aborted ? "aborted" : "found nothing that works");
    return;
  }
  a.c->spd = useSpd;
  a.c->acc = goodAcc ? goodAcc * 7 / 10 : keep.acc;
  applyAxis(a);
  Serial.printf("  %s\r\n", stalled ? "slipped above the last good speed" :
                "no slip up to the maximum: the limit is the firmware's 16000 steps/s, not the motor");
  BlackBox::add("tune %s: speed %lu accel %lu", a.name, (unsigned long)a.c->spd, (unsigned long)a.c->acc);
  con.reply("ok tune %s speed %lu accel %lu (70%% of the last good; 'save' keeps them)", a.name,
            (unsigned long)a.c->spd, (unsigned long)a.c->acc);
}

// ---------------------------------------------------------------- homing
// The home switches are NC contacts to GND with the internal pull-up: free = LOW, pressed or a broken wire = HIGH,
// so a cut wire stops the search at once instead of driving the carriage into the end.
bool switchPressed(int i) { return digitalRead(i ? PIN_Y_HOME : PIN_X_HOME) == HIGH; }

// one homing move of `mm` (signed) at mmPerS; with want 0 / 1 it halts as soon as the switch reads free / pressed
// (3 readings in a row), with want -1 it just runs to the end.
// 1 = done (switch reached, or the end for want -1), 0 = the move ended without the switch,
// -1 = homing took longer than homeTimeS, -2 = aborted (stop, crash, watchdog, heat, battery)
int homeMove(Axis &a, float mm, float mmPerS, int want, uint32_t t0) {
  int i = axisIndex(a);
  if (!prepMove(a)) return -2;
  a.mot.moveWith(a.mot.position() + toSteps(a, mm), max(1.0f, mmPerS * cfg.spm[i]), a.c->acc, 0);
  uint8_t hits = 0;
  while (a.mot.running()) {
    if (want >= 0 && switchPressed(i) == (bool)want) { if (++hits >= 3) { a.mot.halt(); return 1; } }
    else hits = 0;
    service(); busyPoll();
    if (abortReq) { a.mot.halt(); return -2; }
    if (millis() - t0 > cfg.homeTimeS * 1000.0f) { a.mot.halt(); return -1; }
  }
  return want < 0 || switchPressed(i) == (bool)want ? 1 : 0;
}

// fast search towards the switch, off it, `back` mm further, slow touch, then position = home offset.
// The fast search stops at once (no deceleration) so it does not run past the switch's overtravel;
// any steps lost there do not matter, the slow touch sets the position. Returns false after an "err" reply.
// End-stop (stall) search, for axes without a switch. Ideas from Klipper / RepRapFirmware sensorless homing and the
// TMC2209 datasheet (StallGuard4 works in StealthChop, which our driver setup uses; it needs speed, so the search
// runs faster than the switch search, at reduced current so the bump is gentle). Our own rule, not SGTHRS / DIAG
// (the DIAG pins are not wired): once at full speed, learn the normal load over 16 readings, then the end stop =
// two readings in a row below homeSgPct % of it. 1 = end felt, 0 = the move ended without it, -1 timeout,
// -2 aborted, -3 no usable load reading (normal under 20: this driver's StallGuard gives nothing, see `tune`).
int stallMove(Axis &a, float mm, uint32_t t0, uint16_t &normal) {
  int i = axisIndex(a);
  if (!prepMove(a)) return -2;
  uint32_t v = (uint32_t)max(1.0f, cfg.homeSgSpd * cfg.spm[i]);
  a.mot.moveWith(a.mot.position() + toSteps(a, mm), v, a.c->acc, 0);
  uint32_t sum = 0;
  uint8_t n = 0, low = 0;
  normal = 0;
  while (a.mot.running()) {
    service(); busyPoll();
    if (abortReq) { a.mot.halt(); return -2; }
    if (millis() - t0 > cfg.homeTimeS * 1000.0f) { a.mot.halt(); return -1; }
    if (a.mot.speed() * 100UL < v * 95UL) continue;       // still speeding up (or already slowing at the end)
    uint16_t sg;
    if (!a.drv.readLoad(sg)) continue;
    a.sg = sg;
    if (n < 16) {
      sum += sg;
      if (++n == 16) {
        normal = sum / 16;
        if (normal < 20) { a.mot.halt(); return -3; }
      }
      continue;
    }
    if (sg * 100UL < (uint32_t)normal * (uint32_t)cfg.homeSgPct) { if (++low >= 2) { a.mot.halt(); return 1; } }
    else low = 0;
  }
  return 0;
}

bool homeAxisStall(Axis &a, bool trusted) {
  int i = axisIndex(a);
  float dir = cfg.homeDir[i] < 0 ? -1.0f : 1.0f;
  uint32_t t0 = millis();
  uint8_t keepPct = a.crash.pct;
  a.crash.pct = 0;                                     // the bump is wanted here: no CRASH for it
  if (a.ok) a.drv.setCurrent((uint16_t)(a.c->mA * cfg.homeSgCur / 100.0f));
  uint16_t normal = 0;
  // 1. 15 mm away from the end first: the search needs ~12 mm to reach speed and learn the normal load
  int r = stallMove(a, -dir * 15.0f, t0, normal);
  if (r == 0 || r == 1) r = 1;                         // (a bump here = the far end: fine, it is now away from ours)
  // 2. the search: travel + 20 mm towards the end. When the count is trusted, only to the end it expects + 10 mm:
  // 4 Dec the trip missed once (load at the stop stayed above the trip line) and Y ground on the stop for ~9 s.
  float search = cfg.maxMm[i] - cfg.minMm[i] + 20.0f;
  if (trusted) search = min(search, max(10.0f, (toUnits(a, a.mot.position()) - cfg.homeOff[i]) * -dir + 10.0f));
  if (r == 1) r = stallMove(a, dir * search, t0, normal);
  uint16_t atStall = a.sg;
  a.crash.pct = keepPct;
  if (a.ok) a.drv.setCurrent(a.c->mA);
  if (r != 1) {
    if (r == -3) con.reply("err home %s no load reading (normal %u): end-stop homing cannot work on this driver", a.name, normal);
    else if (r == 0) con.reply("err home %s ran %.0f mm without feeling the end (raise homesgpct?)", a.name, search);
    else con.reply("err home %s %s", a.name, r == -2 ? "stopped" : "timeout");
    return false;
  }
  delay(100);                                          // the motor settles against the stop
  event("home %s: load normal %u, at the stop %u (trip below %u)", a.name, normal, atStall,
        (unsigned)(normal * cfg.homeSgPct / 100.0f));
  return true;
}

// homing: on the switch (default) or on the end stop (set xhomesg 1). Reports how far the old step count was off
// when the axis was trusted before (= steps lost since the last homing).
bool homeAxis(Axis &a) {
  int i = axisIndex(a);
  bool trusted = a.homed && !a.lost;
  if (cfg.homeSg[i] >= 0.5f) {
    a.homed = false;
    if (!homeAxisStall(a, trusted)) return false;
    float was = toUnits(a, a.mot.position());          // what the old count says the end is
    a.mot.setPosition(toSteps(a, cfg.homeOff[i]));
    float dir = cfg.homeDir[i] < 0 ? -1.0f : 1.0f;
    int r = homeMove(a, -dir * max(0.5f, cfg.homeBack), cfg.homeSlow * 2, -1, millis());   // off the stop
    if (r != 1) { con.reply("err home %s stopped", a.name); return false; }
    a.lost = false; a.homed = true;
    if (trusted) event("home %s: end stop felt, position %.2f mm (old count said %.2f: %.2f mm lost)", a.name,
                       cfg.homeOff[i], was, was - cfg.homeOff[i]);
    else event("home %s: end stop felt, position %.2f mm", a.name, cfg.homeOff[i]);
    return true;
  }
  float dir = cfg.homeDir[i] < 0 ? -1.0f : 1.0f;
  float back = max(0.5f, cfg.homeBack);
  uint32_t t0 = millis();
  a.homed = false;
  int r = 1;
  if (switchPressed(i)) {                             // already on it (or a broken wire): get off it first
    r = homeMove(a, -dir * 3 * back, cfg.homeSlow * 2, 0, t0);
    if (r == 0) { con.reply("err home %s switch stays pressed (broken wire?)", a.name); return false; }
  }
  if (r == 1) r = homeMove(a, dir * (cfg.maxMm[i] - cfg.minMm[i] + 20.0f), cfg.homeFast, 1, t0);   // travel + 20 mm
  if (r == 1) r = homeMove(a, -dir * 3 * back, cfg.homeSlow * 2, 0, t0);    // off the switch
  if (r == 1) r = homeMove(a, -dir * back, cfg.homeFast, -1, t0);           // a little further
  if (r == 1) r = homeMove(a, dir * 3 * back, cfg.homeSlow, 1, t0);         // slow touch
  if (r != 1) {
    con.reply("err home %s %s", a.name, r == -2 ? "stopped" : "timeout");  // 0 = switch not found: also "timeout"
    return false;
  }
  float was = toUnits(a, a.mot.position());            // where the old count puts the switch point
  a.mot.setPosition(toSteps(a, cfg.homeOff[i]));
  a.lost = false; a.homed = true;
  if (trusted) event("home %s: switch found, position %.2f mm (old count said %.2f: %.2f mm lost)", a.name,
                     cfg.homeOff[i], was, was - cfg.homeOff[i]);
  else event("home %s: switch found, position %.2f mm", a.name, cfg.homeOff[i]);
  return true;
}

void homeCmd() {
  const char *w = con.words() > 1 ? con.word(1) : "all";
  bool all = !strcmp(w, "all");
  Axis *one = findAxis(w);
  if (!all && (!one || one == &AW)) { con.reply("err home x|y|all (the wrist has no switch: set it to its mark, zero w)"); return; }
  if (anyMoving()) { con.reply("err stop the motors first"); return; }
  busy = "home"; abortReq = false;
  bool ok = all ? homeAxis(AX) && homeAxis(AY) : homeAxis(*one);
  busy = nullptr; abortReq = false;
  if (ok) con.reply("ok home %s", all ? "all" : one->name);
}

// ---------------------------------------------------------------- wrist
// absolute angle, 0 = the hand-set mark (zero w). Takes the shorter way round, unless that would wind the magnet
// leads more than wristTurn degrees from the mark (wiring.md: a loose 2-turn coil): then it goes the other way.
bool wristTo(float deg) {
  float cur = toUnits(AW, AW.mot.target());
  float d = fmodf(deg - cur + 180.0f, 360.0f);
  if (d < 0) d += 360.0f;
  float tgt = cur + d - 180.0f;
  if (cfg.wristTurn > 0 && fabsf(tgt) > cfg.wristTurn + 0.01f) {
    float other = tgt - copysignf(360.0f, tgt);
    if (fabsf(other) < fabsf(tgt)) tgt = other;
  }
  if (!prepMove(AW)) return false;
  AW.mot.moveTo(toSteps(AW, tgt));
  return true;
}

// ---------------------------------------------------------------- "set": the v5 settings by name
struct Param { const char *name; float *v; float lo, hi; const char *what; };
const Param PARAMS[] = {
  {"xspm", &cfg.spm[0], 1, 2000, "X steps per mm"},
  {"yspm", &cfg.spm[1], 1, 2000, "Y steps per mm"},
  {"wspd", &cfg.spm[2], 0.1f, 200, "wrist steps per degree"},
  {"xmin", &cfg.minMm[0], -50, 500, "X soft limit low, mm (after homing)"},
  {"xmax", &cfg.maxMm[0], -50, 500, "X soft limit high, mm"},
  {"ymin", &cfg.minMm[1], -50, 500, "Y soft limit low, mm"},
  {"ymax", &cfg.maxMm[1], -50, 500, "Y soft limit high, mm"},
  {"xhome", &cfg.homeOff[0], -50, 500, "X position at the switch, mm"},
  {"yhome", &cfg.homeOff[1], -50, 500, "Y position at the switch, mm"},
  {"xhomedir", &cfg.homeDir[0], -1, 1, "X direction to the switch (-1 / 1)"},
  {"yhomedir", &cfg.homeDir[1], -1, 1, "Y direction to the switch (-1 / 1)"},
  {"homefast", &cfg.homeFast, 1, 100, "homing search speed, mm/s"},
  {"homeslow", &cfg.homeSlow, 0.2f, 20, "homing touch speed, mm/s"},
  {"homeback", &cfg.homeBack, 0.5f, 20, "homing back-off, mm"},
  {"hometime", &cfg.homeTimeS, 2, 120, "homing timeout per axis, s"},
  {"servomin", &cfg.servoMin, 500, 2500, "servo pulse lowest allowed, us (or give 0..180 deg)"},
  {"servomax", &cfg.servoMax, 500, 2500, "servo pulse highest allowed, us (or give 0..180 deg)"},
  {"servoslew", &cfg.servoSlew, 50, 20000, "servo speed limit, us per s"},
  {"maghold", &cfg.magHold, 0, 100, "magnet hold power, %"},
  {"magkick", &cfg.magKickMs, 0, 2000, "magnet full power at switch-on, ms"},
  {"magmax", &cfg.magMaxS, 0, 600, "magnet on-time guard, s (0 = off)"},
  {"magv", &cfg.magV, 0, 25, "magnet rated volts on the battery (hold scaled to it), 0 = no scaling"},
  {"xhomesg", &cfg.homeSg[0], 0, 1, "X homes on: 0 = switch, 1 = end stop felt by the load reading"},
  {"yhomesg", &cfg.homeSg[1], 0, 1, "Y homes on: 0 = switch, 1 = end stop felt by the load reading"},
  {"homesgspd", &cfg.homeSgSpd, 10, 100, "end-stop homing speed, mm/s (the load reading needs speed)"},
  {"homesgcur", &cfg.homeSgCur, 20, 100, "motor current during end-stop homing, % (gentler bump)"},
  {"homesgpct", &cfg.homeSgPct, 10, 90, "end stop = load below this % of the normal (higher = trips sooner)"},
  {"batlow", &cfg.batLow, 0, 25, "battery low warning, V (0 = off)"},
  {"batstop", &cfg.batStop, 0, 25, "battery stop, V (0 = off)"},
  {"wristturn", &cfg.wristTurn, 0, 3600, "wrist may go this far either side of the mark, deg (0 = no limit)"},
};

void setCmd() {
  if (con.words() < 3) {
    for (auto &p : PARAMS) Serial.printf("  %-10s %9.3f  %s\r\n", p.name, *p.v, p.what);
    con.reply("ok set (set <name> <value>; 'save' keeps them)");
    return;
  }
  for (auto &p : PARAMS) {
    if (!con.is(1, p.name)) continue;
    if (p.v == &cfg.spm[0] || p.v == &cfg.spm[1] || p.v == &cfg.spm[2]) {
      if (anyMoving()) { con.reply("err stop the motors first"); return; }
      AX.homed = AY.homed = false;                 // positions in mm change meaning: home again
    }
    float v;
    if (!needNum(2, v, "set <name> <number>")) return;
    bool servoLim = p.v == &cfg.servoMin || p.v == &cfg.servoMax;
    if (servoLim) {                                // like the servo command: 0..180 = degrees, 500..2500 = us
      if (v < 0.0f || (v > 180.0f && v < 500.0f) || v > 2500.0f) {
        con.reply("err set %s <deg 0..180> | <us 500..2500>", p.name); return;
      }
      if (v <= 180.0f) v = 500.0f + v * (2000.0f / 180.0f);
    }
    v = constrain(v, p.lo, p.hi);
    if (p.v == &cfg.homeDir[0] || p.v == &cfg.homeDir[1]) v = v < 0 ? -1.0f : 1.0f;
    if (p.v == &cfg.homeSg[0] || p.v == &cfg.homeSg[1]) v = v >= 0.5f ? 1.0f : 0.0f;
    *p.v = v;
    if (servoLim) con.reply("ok set %s %g (%.1f deg)", p.name, v, (v - 500.0f) * 180.0f / 2000.0f);
    else con.reply("ok set %s %g", p.name, v);
    return;
  }
  con.reply("err set: no setting %s (set alone lists them)", con.word(1));
}

// ---------------------------------------------------------------- move queue
bool queueable(const char *w) {
  static const char *const OK[] = {"g", "m", "r", "line", "gomm", "linemm", "wrist", "servo", "mag", "led", "home", "wait"};
  for (auto s : OK) if (!strcmp(w, s)) return true;
  return false;
}

void queueAdd() {
  if (con.words() < 2) { con.reply("err q <command>"); return; }
  if (!queueable(con.word(1))) {
    con.reply("err q: only g m r line gomm linemm wrist servo mag led home wait"); return;
  }
  long ms;
  if (con.is(1, "wait") && (!con.inum(2, ms) || ms < 0)) { con.reply("err q wait <ms>"); return; }
  char line[MoveQueue::LEN] = "";
  for (uint8_t i = 1; i < con.words(); i++) {
    if (i > 1) strlcat(line, " ", sizeof line);
    strlcat(line, con.word(i), sizeof line);
  }
  if (!queue.push(line)) { con.reply("err q full (%u)", MoveQueue::CAP); return; }
  con.reply("ok q %u", queue.size());
}

void command(bool fromQueue = false);

// called from loop() only (never inside a long command): the next line starts when the motors, the servo and any
// "wait" are finished. A line that answers "err ..." stops the queue (the rest assumes it worked).
void queueStep() {
  if (!qRunning) return;
  if (anyMoving() || lift.moving() || (int32_t)(millis() - qWaitUntil) < 0) return;
  char line[MoveQueue::LEN];
  if (!queue.pop(line)) { qRunning = false; event("q done %u", qDone); return; }
  qDone++;
  if (!strncmp(line, "wait ", 5)) { qWaitUntil = millis() + strtoul(line + 5, nullptr, 10); return; }
  con.load(line);
  con.clearErr();
  command(true);
  if (con.lastWasErr()) queueStop();
}

// ---------------------------------------------------------------- commands
void help() {
  Serial.print(
    "\r\nCommands (axis = x, y or w):\r\n"
    "  status              each driver: answers? current, flags, position, motor temperature\r\n"
    "  m <axis> <steps>    move relative, 3200 steps = 1 turn (16 microsteps)\r\n"
    "  r <axis> <turns>    move relative in turns (can be 0.5, -2 ...)\r\n"
    "  g <axis> <steps>    go to an absolute position\r\n"
    "  line <x> <y>        X and Y together in a straight line to absolute steps (arrive at the same time)\r\n"
    "  zero <axis>         call the present position 0 (also: position trusted again)\r\n"
    "  test                each motor: 1 turn forward, 1 back, one after another\r\n"
    "  all <turns>         all three motors at once\r\n"
    "  stop                stop all motors (decelerate); also aborts a long command and the queue\r\n"
    "in mm / degrees (after 'home' X and Y refuse targets outside the soft limits: err limit x):\r\n"
    "  home x|y|all        find the home switch, position = home offset\r\n"
    "  gomm <axis> <mm>    absolute (wrist: degrees);  linemm <x mm> <y mm>  straight XY line\r\n"
    "  wrist <deg>         absolute wrist angle, shorter way round, 0 = the hand-set mark (zero w)\r\n"
    "  servo <deg> | servo <us> | servo off   lift servo: 0..180 deg (0 = 500 us) or a pulse 500..2500 us,\r\n"
    "                      speed-limited ('event servo done' at the end)\r\n"
    "  mag on | mag off    magnet: full power, then hold %; switches off by itself after the guard time\r\n"
    "  led red 0|1         red LED;  the start button sends 'event start'\r\n"
    "  q <command> | q wait <ms> | qrun | qclear | qstat   move queue: lines run one after another\r\n"
    "  set [name value]    units, soft limits, homing, servo, magnet, battery, wrist (set alone lists them)\r\n"
    "settings (each motor its own; 'save' keeps them in flash):\r\n"
    "  speed [axis] <steps/s>   max speed (up to 16000);  accel [axis] <steps/s^2>\r\n"
    "  jerk [axis] <ms>    S-curve: acceleration builds up over this time (0 = trapezoid); gentle on a stack\r\n"
    "  cur <axis> <mA>     RMS current (limited to the motor's rating);  hold <axis> <%>  current standing\r\n"
    "  dir <axis>          reverse this motor's direction (when it stands)\r\n"
    "  idle <s>            driver off after s seconds standing (0 = never); wakes by itself\r\n"
    "  crash [axis] <%>    stop everything if the load falls below this % of normal (0 = off)\r\n"
    "  heat [axis <rated mA> <tau s>] | heat limits <warn C> <off C>   motor heat model\r\n"
    "  save [name] | load [name] | profiles | forget <name> | defaults   (no name = 'boot', loaded at power-on)\r\n"
    "protection and checks:\r\n"
    "  selftest            check everything: power, battery, drivers, pins, step counting, switches\r\n"
    "  tune <axis> [steps] find the fastest reliable speed and acceleration (needs that much room)\r\n"
    "  log | log crash | log clear   black box: last 64 events (crash copy survives power-off)\r\n"
    "  mem                 ESP32 memory, CPU, temperature, uptime, why it last restarted\r\n"
    "  on <axis> / off <axis>   driver output on / off (off = motor turns freely)\r\n"
    "  pulse <axis> <steps> [us] | reg <axis> | pins <axis>   low-level driver checks\r\n"
    "  for programs: json | stream <ms> | wd <ms> | ping | echo 0/1\r\n");
}

void listProfile(const char *name) { if (strcmp(name, "crashlog")) Serial.printf("  %s\r\n", name); }

// "speed 3200" = all motors, "speed x 3200" = only X; same shape for accel, jerk, crash
bool perAxisSetting(const char *what) {
  Axis *one = findAxis(con.word(1));
  if (con.words() < (one ? 3 : 2)) {        // no value: only show (4 Dec: a bare "speed" set every motor to 50)
    for (auto &a : axes) {
      if (one && one != &a) continue;
      Cfg::Ax &c = *a.c;
      long val = !strcmp(what, "speed") ? c.spd : !strcmp(what, "accel") ? c.acc : !strcmp(what, "jerk") ? c.jerk : c.crashPct;
      Serial.printf("  [%s] %s %ld\r\n", a.name, what, val);
    }
    con.reply("ok %s (%s <value> = all, %s x <value> = one)", what, what, what);
    return true;
  }
  long v;
  if (!con.inum(one ? 2 : 1, v)) { con.reply("err %s [axis] <whole number>", what); return true; }
  for (auto &a : axes) {
    if (one && one != &a) continue;
    Cfg::Ax &c = *a.c;
    if (!strcmp(what, "speed")) c.spd = constrain(v, 50L, (long)StepAxis::MAX_SPEED);
    else if (!strcmp(what, "accel")) c.acc = constrain(v, 100L, 400000L);
    else if (!strcmp(what, "jerk")) c.jerk = constrain(v, 0L, 500L);
    else if (!strcmp(what, "crash")) c.crashPct = constrain(v, 0L, 90L);
    applyAxis(a);
  }
  Axis &shown = one ? *one : axes[0];
  long val = !strcmp(what, "speed") ? shown.c->spd : !strcmp(what, "accel") ? shown.c->acc
           : !strcmp(what, "jerk") ? shown.c->jerk : shown.c->crashPct;
  con.reply("ok %s %s %ld", what, one ? one->name : "all", val);
  return true;
}

void command(bool fromQueue) {
  if (!fromQueue) lastCmd = millis();      // only the laptop feeds the watchdog
  if (con.is(0, "ping")) { wdTripped = false; con.reply("pong"); return; }
  if (con.is(0, "json")) { printJson(); return; }
  if (!fromQueue && !con.is(0, "log")) BlackBox::add("> %s %s %s", con.word(0), con.word(1), con.word(2));
  long n;
  if (con.is(0, "stream")) {
    if (!needInt(1, n, "stream <ms> (0 = off)")) return;
    streamMs = max(0L, n); con.reply("ok stream %lu", (unsigned long)streamMs); return;
  }
  if (con.is(0, "wd")) {
    if (!needInt(1, n, "wd <ms> (0 = off)")) return;
    wdMs = max(0L, n); wdTripped = false; con.reply("ok wd %lu", (unsigned long)wdMs); return;
  }
  if (con.is(0, "echo")) {
    if (!needInt(1, n, "echo 0|1")) return;
    con.setEcho(n != 0); con.reply("ok echo %d", con.echo() ? 1 : 0); return;
  }
  if (con.is(0, "help") || con.is(0, "?")) { help(); return; }
  if (con.is(0, "status")) { for (auto &a : axes) printStatus(a); return; }
  if (con.is(0, "mem")) { printMem(); return; }
  if (con.is(0, "stop")) { stopAll(); queueStop(); con.reply("ok stop"); return; }
  // move queue
  if (con.is(0, "q")) { queueAdd(); return; }
  if (con.is(0, "qrun")) { qRunning = true; qDone = 0; qWaitUntil = 0; con.reply("ok qrun %u", queue.size()); return; }
  if (con.is(0, "qclear")) { queue.clear(); qRunning = false; qWaitUntil = 0; con.reply("ok qclear"); return; }
  if (con.is(0, "qstat")) { con.reply("ok qstat %u %s", queue.size(), qRunning ? "running" : "idle"); return; }
  // lift, magnet, LED
  if (con.is(0, "servo")) {
    if (con.is(1, "off")) { lift.off(); con.reply("ok servo off"); return; }
    // 0..180 = degrees (0 deg = 500 us, 180 deg = 2500 us, as bench/servo_test), 500..2500 = pulse in us (laptop programs)
    float v;
    if (!con.num(1, v) || v < 0.0f || (v > 180.0f && v < 500.0f) || v > 2500.0f) {
      con.reply("err servo <deg 0..180> | <us 500..2500> | servo off"); return;
    }
    float req = v <= 180.0f ? 500.0f + v * (2000.0f / 180.0f) : v;
    uint16_t us = lift.set((uint16_t)lroundf(req), cfg.servoMin, cfg.servoMax, cfg.servoSlew);
    con.reply("ok servo %u (%.1f deg)", us, (us - 500.0f) * 180.0f / 2000.0f); return;
  }
  if (con.is(0, "mag")) {
    if (con.is(1, "on")) magnet.on(cfg.magKickMs, magHoldPct(), cfg.magMaxS);
    else if (con.is(1, "off")) magnet.off();
    else { con.reply("err mag on|off"); return; }
    con.reply("ok mag %s", con.word(1)); return;
  }
  if (con.is(0, "led")) {
    if (!con.is(1, "red") || !con.inum(2, n)) { con.reply("err led red 0|1"); return; }
    ledRed = n != 0;
    digitalWrite(PIN_LED_RED, ledRed ? HIGH : LOW);
    con.reply("ok led red %d", ledRed ? 1 : 0); return;
  }
  if (con.is(0, "set")) { setCmd(); return; }
  // moves in mm / degrees, homing
  if (con.is(0, "home")) { homeCmd(); return; }
  if (con.is(0, "wrist")) {
    float d;
    if (!needNum(1, d, "wrist <deg>")) return;
    if (wristTo(d)) con.reply("ok wrist %s", con.word(1));
    return;
  }
  if (con.is(0, "linemm")) {
    float xm, ym;
    if (!con.num(1, xm) || !con.num(2, ym)) { con.reply("err linemm <x mm> <y mm>"); return; }
    int32_t x = toSteps(AX, xm), y = toSteps(AY, ym);
    if (!limitOk(AX, x) || !limitOk(AY, y)) return;
    con.reply(lineTo(x, y) ? "ok linemm" : "err linemm"); return;
  }
  if (con.is(0, "idle")) {
    if (con.words() < 2) { con.reply("ok idle %lu (idle <s> to change, 0 = never)", (unsigned long)cfg.idleS); return; }
    if (!needInt(1, n, "idle <s> (0 = never)")) return;
    cfg.idleS = max(0L, n); con.reply("ok idle %lu", (unsigned long)cfg.idleS); return;
  }
  if (con.is(0, "speed") || con.is(0, "accel") || con.is(0, "jerk") || con.is(0, "crash")) {
    if (con.is(0, "crash") && con.words() == 1) {
      for (auto &a : axes) Serial.printf("  [%s] stop below %u%% of normal load (normal now %u), crashes so far %lu\r\n",
                                         a.name, a.c->crashPct, a.crash.average(), (unsigned long)crashes);
      return;
    }
    perAxisSetting(con.word(0)); return;
  }
  if (con.is(0, "heat")) {
    if (con.is(1, "limits")) {
      long w, l;
      if (!con.inum(2, w) || !con.inum(3, l)) { con.reply("err heat limits <warn C> <off C>"); return; }
      cfg.warnC = constrain(w, 40L, 120L); cfg.limitC = constrain(l, cfg.warnC + 5L, 130L);
      con.reply("ok heat limits warn %u off %u", cfg.warnC, cfg.limitC); return;
    }
    Axis *a = findAxis(con.word(1));
    long r, t;
    if (a && con.words() >= 3 && (!con.inum(2, r) || !con.inum(3, t))) { con.reply("err heat <axis> <rated mA> <tau s>"); return; }
    if (a && con.words() >= 3) {
      a->c->ratedmA = constrain(r, 100L, 3000L); a->c->tau = constrain(t, 30L, 7200L);
      applyAxis(*a);
    }
    for (auto &x : axes)
      Serial.printf("  [%s] motor ~%.1f C (rated %u mA, tau %u s, running %u mA, standing %u%%)%s\r\n", x.name, x.temp(),
                    x.c->ratedmA, x.c->tau, x.c->mA, x.drv.holdPercent(), x.hot ? " HOT" : x.warm ? " warm" : "");
    con.reply("ok heat (warn %u C: standing current to 20%%, %u C: driver off)", cfg.warnC, cfg.limitC);
    return;
  }
  if (con.is(0, "save")) {
    const char *n = con.words() > 1 ? con.word(1) : "boot";
    if (strlen(n) > 15 || !strcmp(n, "crashlog")) { con.reply("err name: up to 15 letters, not crashlog"); return; }
    bool ok = Settings::save(n, &cfg, sizeof cfg);
    if (ok) strlcpy(profileName, n, sizeof profileName);
    con.reply(ok ? "ok save %s" : "err save %s failed", n); return;
  }
  if (con.is(0, "load")) {
    const char *n = con.words() > 1 ? con.word(1) : "boot";
    if (anyMoving()) { con.reply("err stop the motors first"); return; }
    con.reply(loadProfile(n) ? "ok load %s" : "err no profile %s (see: profiles)", n); return;
  }
  if (con.is(0, "defaults")) {
    if (anyMoving()) { con.reply("err stop the motors first"); return; }
    cfg = DEFAULTS; strlcpy(profileName, "defaults", sizeof profileName); applyAll();
    con.reply("ok defaults (not saved: 'save' to make them the power-on settings)"); return;
  }
  if (con.is(0, "profiles")) { Settings::list(listProfile); con.reply("ok profiles (now: %s)", profileName); return; }
  if (con.is(0, "forget")) { con.reply(Settings::remove(con.word(1)) ? "ok forget %s" : "err no profile %s", con.word(1)); return; }
  if (con.is(0, "log")) {
    if (con.is(1, "clear")) { BlackBox::clear(); con.reply("ok log clear"); return; }
    if (con.is(1, "crash")) {
      static BlackBox::Log l;                  // 3 kB: not on the stack
      if (!Settings::load("crashlog", &l, sizeof l)) { con.reply("ok log crash: no crash recorded"); return; }
      Serial.print("black box copied after the last crash:\r\n");
      BlackBox::print(Serial, &l);
      con.reply("ok log crash"); return;
    }
    Serial.printf("black box (boot no. %lu now):\r\n", (unsigned long)BlackBox::boots());
    BlackBox::print(Serial);
    con.reply("ok log"); return;
  }
  if (con.is(0, "selftest")) {
    if (anyMoving()) { con.reply("err stop the motors first"); return; }
    busy = "selftest"; abortReq = false; selfTest(); busy = nullptr; return;
  }
  if (con.is(0, "test")) {
    busy = "test"; abortReq = false;
    for (auto &a : axes) {
      Serial.printf("[%s] 1 turn forward, 1 back\r\n", a.name);
      if (!prepMove(a)) continue;
      a.mot.move(STEPS_PER_REV);  if (!waitMoves()) break;
      waitMs(300);
      a.mot.move(-STEPS_PER_REV); if (!waitMoves()) break;
      waitMs(300);
    }
    busy = nullptr;
    con.reply(abortReq ? "err test stopped" : "ok test"); abortReq = false; return;
  }
  if (con.is(0, "all")) {
    float turns;
    if (!needNum(1, turns, "all <turns>")) return;
    long s = lroundf(turns * STEPS_PER_REV);
    for (auto &a : axes) if (!limitOk(a, a.mot.target() + s)) return;
    for (auto &a : axes) if (prepMove(a)) a.mot.move(s);
    con.reply("ok all"); return;
  }
  if (con.is(0, "line")) {
    long xs, ys;
    if (!con.inum(1, xs) || !con.inum(2, ys)) { con.reply("err line <x steps> <y steps>"); return; }
    if (!limitOk(AX, xs) || !limitOk(AY, ys)) return;
    con.reply(lineTo(xs, ys) ? "ok line" : "err line"); return;
  }

  Axis *a = findAxis(con.word(1));
  if (!a) { con.reply("err unknown command or axis - type help"); return; }
  if (con.is(0, "m") || con.is(0, "r") || con.is(0, "g") || con.is(0, "gomm")) {
    float v;
    bool steps = con.is(0, "m") || con.is(0, "g");
    if (!con.num(2, v) || (steps && v != floorf(v))) {
      con.reply("err %s <axis> <%s>", con.word(0), con.is(0, "m") || con.is(0, "g") ? "whole steps" : con.is(0, "r") ? "turns" : "mm / deg");
      return;
    }
    int32_t t = con.is(0, "m") ? a->mot.target() + (int32_t)v
              : con.is(0, "r") ? a->mot.target() + lroundf(v * STEPS_PER_REV)
              : con.is(0, "g") ? (int32_t)v : toSteps(*a, v);
    if (!limitOk(*a, t) || !prepMove(*a)) return;
    a->mot.moveTo(t);
    con.reply("ok %s %s", con.word(0), a->name); return;
  }
  // zero: position trusted again. No home switches yet (2 Dec): Egor zeroes X and Y by hand at the switch end, so a
  // zero counts as homed and the soft limits apply from now on (before: limits only after "home", and a move ran
  // past the Y end of travel)
  if (con.is(0, "zero")) {
    a->mot.setPosition(0); a->lost = false; a->homed = true;
    if (a - axes < 2) con.reply("ok zero %s (soft limits on: %.0f..%.0f mm)", a->name, cfg.minMm[a - axes], cfg.maxMm[a - axes]);
    else con.reply("ok zero %s", a->name);
    return;
  }
  if (con.is(0, "tune")) {
    if (anyMoving()) { con.reply("err stop the motors first"); return; }
    busy = "tune"; abortReq = false;
    long st = STEPS_PER_REV;
    if (con.words() > 2 && !con.inum(2, st)) { busy = nullptr; con.reply("err tune <axis> [steps]"); return; }
    tune(*a, constrain(st, 400L, 100000L));
    busy = nullptr; abortReq = false; return;
  }
  if (con.is(0, "cur"))  {
    if (con.words() < 3) { con.reply("ok cur %s %u (cur <axis> <mA> to change)", a->name, a->c->mA); return; }
    if (!needInt(2, n, "cur <axis> <mA>")) return;
    uint16_t mA = constrain(n, 100L, (long)a->c->ratedmA);
    a->c->mA = mA; applyAxis(*a);
    con.reply("ok cur %s %u%s", a->name, mA, n > a->c->ratedmA ? " (limited to the motor's rating)" : ""); return;
  }
  if (con.is(0, "hold")) {
    if (con.words() < 3) { con.reply("ok hold %s %u (hold <axis> <%%> to change)", a->name, a->c->hold); return; }
    if (!needInt(2, n, "hold <axis> <%>")) return;
    a->c->hold = constrain(n, 0L, 100L); applyAxis(*a);
    con.reply("ok hold %s %u", a->name, a->c->hold); return;
  }
  if (con.is(0, "on"))   {
    if (a->hot) { con.reply("err %s too hot", a->name); return; }
    a->drv.enable(true); a->sleeping = false; a->lastActive = millis(); con.reply("ok on %s", a->name); return;
  }
  if (con.is(0, "off"))  { a->mot.halt(); a->drv.enable(false); a->sleeping = false; loseAxis(*a); con.reply("ok off %s", a->name); return; }
  if (con.is(0, "dir"))  {
    if (a->mot.running()) { con.reply("err %s is moving - stop it first", a->name); return; }
    a->c->inv = !a->c->inv; applyAxis(*a);
    if (a->homed) loseAxis(*a);              // + now points the other way: the soft limits would guard the wrong side
    con.reply("ok dir %s %d", a->name, a->c->inv); return;
  }
  if (con.is(0, "pulse")) {
    if (a->mot.running()) { con.reply("err motor moving"); return; }
    long cnt, us = 1000;                     // 1000 us = 1000 steps/s
    if (!con.inum(2, cnt) || (con.words() > 3 && !con.inum(3, us))) { con.reply("err pulse <axis> <steps> [us]"); return; }
    us = constrain(us, 100L, 100000L);
    pulses(*a, cnt, us);
    con.reply("ok pulse %s %ld", a->name, cnt); return;
  }
  if (con.is(0, "pins")) {
    if (a->mot.running()) { con.reply("err motor moving"); return; }
    int w = pinCheck(*a, true);
    con.reply(w ? "err pins %s: %d wrong" : "ok pins %s", a->name, w); return;
  }
  if (con.is(0, "reg")) {
    const struct { const char *n; uint8_t r; } regs[] = {
      {"GCONF", Tmc2209::GCONF}, {"GSTAT", Tmc2209::GSTAT}, {"IFCNT", Tmc2209::IFCNT}, {"IOIN", Tmc2209::IOIN},
      {"CHOPCONF", Tmc2209::CHOPCONF}, {"DRV_STATUS", Tmc2209::DRV_STATUS}, {"PWMCONF", Tmc2209::PWMCONF}, {"MSCNT", 0x6A}};
    for (auto &g : regs) {
      uint32_t v;
      if (a->drv.readReg(g.r, v)) Serial.printf("  %-10s 0x%08lX\r\n", g.n, (unsigned long)v);
      else Serial.printf("  %-10s no answer\r\n", g.n);
    }
    a->drv.version();
    Serial.printf("  raw bytes back for a read (%u):", a->drv.lastRxLen());
    for (uint8_t i = 0; i < a->drv.lastRxLen(); i++) Serial.printf(" %02X", a->drv.lastRx()[i]);
    Serial.print("\r\n  0 bytes = nothing on the wire (RX/TX pins, 1k resistor, cable); 4 bytes = only our echo, the driver"
                 " is silent (drive power off? address?); 12 = echo + answer\r\n");
    con.reply("ok reg %s", a->name); return;
  }
  con.reply("err unknown command - type help");
}

// ---------------------------------------------------------------- main
void setup() {
  Serial.setTxBufferSize(4096);           // status lines go out in the background
  Serial.begin(115200);
  delay(500);
  BlackBox::begin();
  Settings::begin();
  Serial.print("\r\nETZ plotter firmware v5 (X, Y, wrist, lift, magnet), no outside libraries. Radio is never started.\r\n");
  Serial.printf("last reset: %s, boot no. %lu\r\n", resetReason(), (unsigned long)BlackBox::boots());
  if (crashedLastTime()) {                 // keep the black box from before the crash, also through a power-off
    Settings::save("crashlog", &BlackBox::live(), sizeof(BlackBox::Log));
    Serial.print("the last run ended in a crash / brownout: 'log crash' shows what happened before it\r\n");
  }
  BlackBox::add("boot: %s", resetReason());
  pinMode(PIN_STOP_SENSE, INPUT);
  stopSense.reset(digitalRead(PIN_STOP_SENSE));   // off at power-on (USB bench, stop pressed): no event for it
  pinMode(PIN_X_HOME, INPUT_PULLUP); pinMode(PIN_Y_HOME, INPUT_PULLUP);   // 38 / 48: inputs ONLY (board RGB LED)
  pinMode(PIN_START, INPUT_PULLUP);
  startBtn.reset(digitalRead(PIN_START));     // held at power-on: no "start" until it is let go and pressed again
  pinMode(PIN_LED_RED, OUTPUT); digitalWrite(PIN_LED_RED, LOW);
  if (!magnet.begin(PIN_MAG_IO)) Serial.print("err magnet PWM did not start\r\n");
  if (!lift.begin(PIN_SERVO)) Serial.print("err servo PWM did not start\r\n");
  for (int i = 0; i < 3; i++) axes[i].c = &cfg.ax[i];
  if (loadProfile("boot")) Serial.print("settings: profile 'boot' from flash\r\n");
  else Serial.print("settings: defaults (nothing saved yet)\r\n");
  Serial2.begin(115200, SERIAL_8N1, PIN_TMC_RX, PIN_TMC_TX);
  delay(50);
  StepAxis *motors[3];
  for (int i = 0; i < 3; i++) {
    Axis &a = axes[i];
    motors[i] = &a.mot;
    a.ok = a.drv.begin(a.c->mA, MICROSTEPS);
    applyAxis(a);
    Serial.printf("[%s] UART address %u: %s\r\n", a.name, a.addr,
                  a.ok ? "driver answered, configured" : "NO ANSWER (is the battery / drive power on? cable? address?)");
  }
  if (!StepAxis::begin(motors, 3)) Serial.print("err step timer did not start\r\n");
  Serial.print("type help for the commands\r\n");
  lastCmd = millis();
  for (auto &a : axes) a.lastActive = millis();
  con.prompt();
}

void loop() {
  if (con.poll()) { command(); con.prompt(); }
  service();
  queueStep();
}
