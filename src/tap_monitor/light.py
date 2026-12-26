"""
The mirror's WS281x LED strip (driven via rpi_ws281x). main.py toggles it on a double tap.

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

Check the strip on its own with:
    /venv/mirror/bin/python -u light.py    # cycles red, green, blue, white for 2 s each
"""

import os
import sys
import time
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


class Light:
    def __init__(self):
        # PWM/PCM pins need root for /dev/mem; failing later in rpi_ws281x ends in a segfault
        if ledPin != 10 and os.geteuid() != 0:
            raise PermissionError("rpi_ws281x needs root to drive GPIO{}. Run: sudo {} {}".format(
                ledPin, sys.executable, " ".join(sys.argv)))

        self.strip = PixelStrip(ledCount, ledPin, ledFreqHz, ledDma, ledInvert, ledBrightness, ledChannel)
        self.strip.begin()
        self.isOn = False
        self.fill(offColor)
        print("LED strip started: {} LEDs on GPIO{}, brightness {}/255".format(ledCount, ledPin, ledBrightness), flush=True)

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
    light = Light()
    try:
        for name, color in (("red", Color(255, 0, 0)), ("green", Color(0, 255, 0)),
                            ("blue", Color(0, 0, 255)), ("white", onColor)):
            print("Test:", name, flush=True)
            light.fill(color)
            time.sleep(2)
    except KeyboardInterrupt:
        pass
    finally:
        light.off()  # don't leave the strip lit when the script stops
