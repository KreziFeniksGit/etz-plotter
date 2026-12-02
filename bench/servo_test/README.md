# Servo bench test

Small separate PlatformIO project: type an angle in the serial monitor, the MG996R goes there. Nothing else runs
(no steppers, no magnet). Uses our own `SlewServo` from `firmware/lib` (speed-limited moves).

## Wiring (before the boards are built)
- Servo signal (orange) -> ESP32 **GPIO41** (a 1 k resistor in series is good, the power board has one).
- Servo + (red) -> a separate **5..6 V supply that can give 2..3 A** (the Mini560 servo regulator, or a bench supply).
  NOT the ESP32's 5V pin: the MG996R pulls up to about 2.5 A when it stalls and resets the board / USB.
- Servo - (brown) -> supply GND **and** ESP32 GND (common ground, or the signal means nothing).

## Use
1. VS Code: File > Open Folder > `bench/servo_test` (its own project, not `firmware/`).
2. Board on the USB port marked "UART". Upload (arrow), then Serial Monitor (plug), 115200.
3. Type and press Enter:

| Type | What |
|---|---|
| `90` | go to 90 deg (0..180, decimals ok) |
| `us 1500` | raw pulse in us (500..2500) |
| `off` | no pulses: servo limp |
| `speed 60` | speed limit in deg/s (`speed 0` = full speed) |
| `limit 60 120` | allowed angle range |
| `cal 500 2500` | pulse at 0 and 180 deg (default 500 / 2500) |
| `?` | help |

Settings are not saved: they reset at every power-up.

## Careful
- The servo is limp until the first command, then **jumps** to it at full speed (it does not know where it was).
  Send `90` first, with nothing on the horn.
- Test it loose first (horn only). On the wrist module the arms only move about 25 deg (face 5..40 mm):
  with the arms on, set `limit 80 100` first and widen slowly, or the arm hits its stops and strips the gears.
- 0 deg = 500 us and 180 deg = 2500 us is a guess for MG996R clones. If it buzzes or presses at the ends, it is
  past its stop: go back, then narrow the range with `cal`.
- The main firmware uses pulses, not degrees: `servo 1500`. The pulse numbers you find here work there too.
