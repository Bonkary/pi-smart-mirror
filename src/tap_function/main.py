"""
Double-tap listener for a Raspberry Pi 3B+ + ADXL345 (I2C, via smbus2).

The ADXL345 does the tap detection in hardware and latches the result in its
INT_SOURCE register. The Pi polls that register over I2C (reading it also
clears it), so INT1 does not need to be wired.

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
listen(on_double_tap=...) (e.g. from a background thread).
"""

import argparse
import struct
import threading
import time
from smbus2 import SMBus

# ---- Bus configuration -------------------------------------------------------
i2cBusNumber = 1      # GPIO2/GPIO3 are I2C bus 1 on the 3B+
adxlAddresses = (0x53, 0x1D)  # 0x53 with SDO -> GND; 0x1D with SDO -> 3V3
pollInterval = 0.005  # seconds between INT_SOURCE reads

# Prints single taps and peak acceleration once a second.
# Set to False once double taps are detected reliably.
debugMode = False

# ---- ADXL345 registers -------------------------------------------------------
regDevId = 0x00
regThreshTap = 0x1D   # 62.5 mg/LSB
regDur = 0x21         # 625 us/LSB  - max time above threshold to count as a tap
regLatent = 0x22      # 1.25 ms/LSB - wait after 1st tap before the window opens
regWindow = 0x23      # 1.25 ms/LSB - time in which the 2nd tap must happen
regTapAxes = 0x2A
regBwRate = 0x2C
regPowerCtl = 0x2D
regIntEnable = 0x2E
regIntMap = 0x2F
regIntSource = 0x30
regDataFormat = 0x31
regDataX0 = 0x32

expectedDevId = 0xE5
doubleTapBit = 0x20
singleTapBit = 0x40
gPerLsb = 0.0039      # full-resolution mode: 3.9 mg/LSB

# ---- Tap tuning (adjust if taps are missed or false-trigger) -----------------
tapThreshold = 0x20   # 32 * 62.5 mg = 2 g   (lower = more sensitive)
tapDuration = 0x20    # 32 * 625 us  = 20 ms (max time a tap may stay above threshold)
tapLatency = 0x10     # 16 * 1.25 ms = 20 ms (quiet time after 1st tap)
tapWindow = 0xF0      # 240 * 1.25 ms = 300 ms (time allowed for the 2nd tap)
tapAxes = 0x07        # enable X, Y and Z
outputRate = 0x0D     # 800 Hz; tap detection is unreliable at low rates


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
        self.write_reg(regLatent, tapLatency)
        self.write_reg(regWindow, tapWindow)
        self.write_reg(regTapAxes, tapAxes)

        self.write_reg(regIntMap, 0x00)
        # Single tap is enabled too, so debug mode can show taps that didn't pair up
        self.write_reg(regIntEnable, doubleTapBit | singleTapBit)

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


def default_on_double_tap() -> None:
    print("DOUBLE_TAP", flush=True)


def listen(on_double_tap=default_on_double_tap, stop_event: threading.Event | None = None) -> None:
    """Poll the ADXL345 and call on_double_tap() for each double tap until stop_event is set."""
    with SMBus(i2cBusNumber) as bus:
        accel = open_adxl(bus)
        print("ADXL345 ready at 0x{:02X} - waiting for double tap (threshold {:.2f} g)".format(
            accel.address, tapThreshold * 0.0625), flush=True)
        if debugMode:
            print("Resting reading (g):", ["{:.2f}".format(v) for v in accel.read_g()],
                  "- one axis should be about +/-1.00", flush=True)

        peakG = 0.0
        lastReport = time.monotonic()

        while stop_event is None or not stop_event.is_set():
            source = accel.read_int_source()
            if source & doubleTapBit:
                on_double_tap()
            elif debugMode and source & singleTapBit:
                print("single tap", flush=True)

            if debugMode:
                gX, gY, gZ = accel.read_g()
                peakG = max(peakG, abs(gX), abs(gY), abs(gZ))
                if time.monotonic() - lastReport >= 1.0:
                    print("peak {:.2f} g (tap threshold {:.2f} g)".format(peakG, tapThreshold * 0.0625), flush=True)
                    peakG = 0.0
                    lastReport = time.monotonic()

            time.sleep(pollInterval)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Print DOUBLE_TAP when the ADXL345 is double-tapped.")
    parser.add_argument("--debug", action="store_true", help="print single taps and peak g once a second")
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
