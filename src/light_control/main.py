"""
Toggle the mirror's WS281x LED strip on/off with a double tap on the ADXL345.

Tap detection comes from ../tap_function/main.py; this script only drives the
LEDs (via rpi_ws281x) and flips them each time a double tap is reported.

Wiring (change the settings below if yours differ):
    Strip DIN -> GPIO10 / MOSI (pin 19) - SPI; through a 3.3 V -> 5 V level shifter if you have one
    Strip GND -> Pi GND            - must share ground with the strip's 5 V supply
    Strip 5V  -> external 5 V supply sized for the strip (not the Pi's 5 V pin for long strips)

The strip is driven over SPI (GPIO10) rather than PWM (GPIO18) because on a
3B+ the PWM hardware is shared with the 3.5 mm headphone jack, so driving the
LEDs from GPIO18 garbles the speakers.

One-time setup on the Pi for SPI:
    sudo raspi-config nonint do_spi 0          # enable SPI
    sudo usermod -aG spi,gpio $USER            # then log out/in, so no sudo is needed
    # in /boot/firmware/config.txt, add these so the SPI timing stays stable
    # (the 3B+'s SPI clock follows the core clock, which otherwise scales):
    #     core_freq=250
    #     core_freq_min=250
    # then reboot

Run with:
    /venv/mirror/bin/python -u main.py
Options: --debug and --threshold are passed through to the tap listener.
"""

import argparse
import importlib.util
import os
import sys
import time
from pathlib import Path
from rpi_ws281x import PixelStrip, Color

# ---- LED strip configuration -------------------------------------------------
ledCount = 60          # number of LEDs on the strip
ledPin = 10            # GPIO10 (SPI) - GPIO18 (PWM) clashes with the headphone jack
ledFreqHz = 800_000    # WS2812/WS2811 signal frequency
ledDma = 10            # DMA channel (only used for PWM/PCM pins)
ledBrightness = round(255 * 0.40)  # capped at ~40% (102 of 255)
ledInvert = False      # True only if the data line goes through an inverting transistor
ledChannel = 0         # 0 for GPIO18/GPIO10, 1 for GPIO13/19

onColor = Color(255, 255, 255)  # colour when the light is on (r, g, b)
offColor = Color(0, 0, 0)

# ---- Load the tap listener from ../tap_function/main.py ----------------------
_tapPath = Path(__file__).resolve().parent.parent / "tap_function" / "main.py"
_tapSpec = importlib.util.spec_from_file_location("tap_function", _tapPath)
tap = importlib.util.module_from_spec(_tapSpec)
_tapSpec.loader.exec_module(tap)


class Light:
    def __init__(self):
        self.strip = PixelStrip(ledCount, ledPin, ledFreqHz, ledDma, ledInvert, ledBrightness, ledChannel)
        self.strip.begin()
        self.isOn = False
        self.fill(offColor)

    def fill(self, color: int) -> None:
        for index in range(self.strip.numPixels()):
            self.strip.setPixelColor(index, color)
        self.strip.show()

    def toggle(self) -> None:
        self.isOn = not self.isOn
        self.fill(onColor if self.isOn else offColor)
        print("Light", "ON" if self.isOn else "OFF", flush=True)

    def off(self) -> None:
        self.isOn = False
        self.fill(offColor)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Toggle the LED strip on each double tap.")
    parser.add_argument("--debug", action="store_true", help="show the tap listener's debug output")
    parser.add_argument("--threshold", type=float, help="tap threshold in g (default {:.2f})".format(tap.tapThreshold * 0.0625))
    parser.add_argument("--test", action="store_true",
                        help="skip tap detection: cycle red, green, blue, white for 2 s each, then exit")
    args = parser.parse_args()
    if args.debug:
        tap.debugMode = True
    if args.threshold is not None:
        tap.tapThreshold = max(1, min(255, round(args.threshold / 0.0625)))

    # PWM/PCM pins need root for /dev/mem; failing later in rpi_ws281x ends in a segfault
    if ledPin != 10 and os.geteuid() != 0:
        sys.exit("rpi_ws281x needs root to drive GPIO{}. Run: sudo {} {}".format(
            ledPin, sys.executable, " ".join(sys.argv)))

    light = Light()
    print("LED strip started: {} LEDs on GPIO{}, brightness {}/255".format(ledCount, ledPin, ledBrightness), flush=True)
    try:
        if args.test:
            for name, color in (("red", Color(255, 0, 0)), ("green", Color(0, 255, 0)),
                                ("blue", Color(0, 0, 255)), ("white", onColor)):
                print("Test:", name, flush=True)
                light.fill(color)
                time.sleep(2)
        else:
            tap.listen(on_double_tap=light.toggle)
    except KeyboardInterrupt:
        pass
    finally:
        light.off()  # don't leave the strip lit when the script stops
