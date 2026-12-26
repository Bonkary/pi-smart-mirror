"""
Tap counter for a Raspberry Pi 3B+ + ADXL345 (I2C, via smbus2).

The ADXL345 detects single taps in hardware and latches them in its
INT_SOURCE register. The Pi polls that register over I2C (reading it also
clears it), so INT1 does not need to be wired. Taps are counted in software:
once no new tap arrives for tapGapSeconds, the total is reported
(1 = single tap, 2 = double tap, 3 = triple tap, ...).

Wiring:
    ADXL345 VCC -> 3V3          (pin 1 or 17)
    ADXL345 GND -> GND          (pin 6 or 9)
    ADXL345 SDA -> GPIO2 / SDA1 (pin 3)
    ADXL345 SCL -> GPIO3 / SCL1 (pin 5)
    ADXL345 CS  -> 3V3          (holding CS high selects I2C mode)
    ADXL345 SDO -> GND          (sets the I2C address to 0x53)

Setup on the Pi:
    sudo raspi-config nonint do_i2c 0   # enable I2C (or Interface Options -> I2C)
    sudo usermod -aG i2c $USER          # then log out/in, so no sudo is needed
    pip install smbus2
    i2cdetect -y 1                      # optional: 53 should appear in the grid

Run standalone with `python main.py` (add --debug to see what the sensor
feels, and --threshold 1.0 to make taps easier to trigger), or import it and call
listen(on_taps=...) (e.g. from a background thread); on_taps receives the count.
"""

import argparse
import struct
import threading
import time
from smbus2 import SMBus

from mirrorctl import sendMirrorCommand

# ---- Bus configuration -------------------------------------------------------
i2cBusNumber = 1      # GPIO2/GPIO3 are I2C bus 1 on the 3B+
adxlAddresses = (0x53, 0x1D)  # 0x53 with SDO -> GND; 0x1D with SDO -> 3V3
pollInterval = 0.005  # seconds between INT_SOURCE reads

# Prints each tap as it's counted and peak acceleration once a second.
# Set to False once taps are detected reliably.
debugMode = False

# ---- ADXL345 registers -------------------------------------------------------
regDevId = 0x00
regThreshTap = 0x1D   # 62.5 mg/LSB
regDur = 0x21         # 625 us/LSB  - max time above threshold to count as a tap
regTapAxes = 0x2A
regBwRate = 0x2C
regPowerCtl = 0x2D
regIntEnable = 0x2E
regIntMap = 0x2F
regIntSource = 0x30
regDataFormat = 0x31
regDataX0 = 0x32

expectedDevId = 0xE5
singleTapBit = 0x40
gPerLsb = 0.0039      # full-resolution mode: 3.9 mg/LSB

# ---- Tap tuning (adjust if taps are missed or false-trigger) -----------------
tapThreshold = 0x20   # 32 * 62.5 mg = 2 g   (lower = more sensitive)
tapDuration = 0x20    # 32 * 625 us  = 20 ms (max time a tap may stay above threshold)
tapAxes = 0x07        # enable X, Y and Z
outputRate = 0x0D     # 800 Hz; tap detection is unreliable at low rates

# ---- Tap counting (software) -------------------------------------------------
tapGapSeconds = 0.4   # a sequence ends once no tap arrives for this long
tapDebounce = 0.06    # ignore taps closer together than this (vibration ringing)


class ADXL345:
    def __init__(self, i2c_bus: SMBus, address: int):
        self.bus = i2c_bus
        self.address = address

        devId = self.read_reg(regDevId)
        if devId != expectedDevId:
            raise OSError("ADXL345 not found at 0x{:02X} (DEVID=0x{:02X})".format(address, devId))

        self.configure_taps()

    def write_reg(self, reg: int, value: int) -> None:
        self.bus.write_byte_data(self.address, reg, value)

    def read_reg(self, reg: int) -> int:
        return self.bus.read_byte_data(self.address, reg)

    def configure_taps(self) -> None:
        # Standby while configuring
        self.write_reg(regPowerCtl, 0x00)

        self.write_reg(regDataFormat, 0x0B)   # full resolution, +/-16 g
        self.write_reg(regBwRate, outputRate)

        self.write_reg(regThreshTap, tapThreshold)
        self.write_reg(regDur, tapDuration)
        self.write_reg(regTapAxes, tapAxes)

        self.write_reg(regIntMap, 0x00)
        # Only single taps: multi-taps are counted in software
        self.write_reg(regIntEnable, singleTapBit)

        # Clear anything latched, then start measuring
        self.read_reg(regIntSource)
        self.write_reg(regPowerCtl, 0x08)

    def read_int_source(self) -> int:
        # Reading INT_SOURCE clears the latched tap bits
        return self.read_reg(regIntSource)

    def read_g(self) -> tuple[float, float, float]:
        raw = bytes(self.bus.read_i2c_block_data(self.address, regDataX0, 6))
        rawX, rawY, rawZ = struct.unpack("<hhh", raw)
        return rawX * gPerLsb, rawY * gPerLsb, rawZ * gPerLsb


def open_adxl(i2c_bus: SMBus) -> ADXL345:
    """Return the ADXL345 at whichever address answers, or raise."""
    for candidate in adxlAddresses:
        try:
            return ADXL345(i2c_bus, candidate)
        except OSError:
            continue  # nothing at this address (or not an ADXL345)
    raise OSError(
        "No ADXL345 on I2C bus {} at {}. Check that I2C is enabled, VCC/GND, "
        "SDA (pin 3) / SCL (pin 5) not swapped, CS tied to 3V3, SDO tied to GND.".format(
            i2cBusNumber, [hex(a) for a in adxlAddresses]
        )
    )


# ---- Tap actions -------------------------------------------------------------
light = None  # created on the first double tap, so counting works without the LED strip


def get_light():
    """Create the LED strip's Light (light.py) once; imported here so rpi_ws281x is only needed for the strip."""
    global light
    if light is None:
        from light import Light
        light = Light()
    return light


def toggle_mirror_modules() -> None:
    """Hide the mirror's modules if they're showing, or show them if they're hidden (PiSideMirror's command socket)."""
    try:
        reply = sendMirrorCommand("toggleModules")
    except OSError as error:
        print("Can't reach PiSideMirror ({}). Is it running as this user?".format(error), flush=True)
        return
    if reply.get("ok"):
        print("Mirror modules", "HIDDEN" if reply.get("hidden") else "SHOWN", flush=True)
    else:
        print("PiSideMirror refused toggleModules:", reply.get("error"), flush=True)


def default_on_taps(tap_count: int) -> None:
    print("TAPS {}".format(tap_count), flush=True)
    try:
        if tap_count == 2:
            get_light().toggle()  # Toggle the LED Strip on/off
        elif tap_count >= 3:
            toggle_mirror_modules()  # Hide the mirror's modules, or show them if hidden
    except Exception as error:  # a missing LED strip/display shouldn't stop tap listening
        print("Tap action failed:", error, flush=True)


def listen(on_taps=default_on_taps, stop_event: threading.Event | None = None) -> None:
    """Poll the ADXL345 and call on_taps(count) after each burst of taps until stop_event is set.

    A burst ends once no new tap arrives for tapGapSeconds, so the callback
    fires that long after the last tap.
    """
    with SMBus(i2cBusNumber) as bus:
        accel = open_adxl(bus)
        print("ADXL345 ready at 0x{:02X} - counting taps (threshold {:.2f} g)".format(
            accel.address, tapThreshold * 0.0625), flush=True)
        if debugMode:
            print("Resting reading (g):", ["{:.2f}".format(v) for v in accel.read_g()],
                  "- one axis should be about +/-1.00", flush=True)

        peakG = 0.0
        lastReport = time.monotonic()
        tapCount = 0
        lastTap = 0.0

        while stop_event is None or not stop_event.is_set():
            source = accel.read_int_source()
            now = time.monotonic()
            if source & singleTapBit and now - lastTap >= tapDebounce:
                tapCount += 1
                lastTap = now
                if debugMode:
                    print("tap {}".format(tapCount), flush=True)
            elif tapCount and now - lastTap >= tapGapSeconds:
                on_taps(tapCount)
                tapCount = 0

            if debugMode:
                gX, gY, gZ = accel.read_g()
                peakG = max(peakG, abs(gX), abs(gY), abs(gZ))
                if time.monotonic() - lastReport >= 1.0:
                    print("peak {:.2f} g (tap threshold {:.2f} g)".format(peakG, tapThreshold * 0.0625), flush=True)
                    peakG = 0.0
                    lastReport = time.monotonic()

            time.sleep(pollInterval)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Print TAPS <n> after each burst of taps on the ADXL345.")
    parser.add_argument("--debug", action="store_true", help="print each tap and peak g once a second")
    parser.add_argument("--threshold", type=float, help="tap threshold in g (default {:.2f})".format(tapThreshold * 0.0625))
    args = parser.parse_args()
    if args.debug:
        debugMode = True
    if args.threshold is not None:
        tapThreshold = max(1, min(255, round(args.threshold / 0.0625)))
    try:
        listen()
    except KeyboardInterrupt:
        pass
    finally:
        if light is not None:
            light.off()  # don't leave the strip lit when the script stops
