import sounddevice as sd
import numpy as np
from constants import *
import queue
import pygame

pygame.init()
CHUNKS = queue.Queue()

def on_audio(indata, frames, time_info, status):
    CHUNKS.put(bytes(indata))

def resampling_callback(native_rate):
    """Callback that downsamples native_rate mic audio to AudioConfig.Rate."""
    def callback(indata, frames, time_info, status):
        samples = np.frombuffer(indata, dtype=np.int16).astype(np.float32)
        nOut = round(len(samples) * AudioConfig.Rate / native_rate)
        resampled = np.interp(np.linspace(0, len(samples) - 1, nOut), np.arange(len(samples)), samples)
        CHUNKS.put(resampled.astype(np.int16).tobytes())
    return callback

def open_mic() -> sd.RawInputStream:
    """Open and start the mic; each callback puts a chunk of 16-bit mono audio at AudioConfig.Rate into CHUNKS."""
    try:
        sd.check_input_settings(channels=1, dtype="int16", samplerate=AudioConfig.Rate)
        stream = sd.RawInputStream(
            samplerate=AudioConfig.Rate,
            channels=1,
            dtype="int16",
            blocksize=AudioConfig.Chunk,
            callback=on_audio,
        )
    except sd.PortAudioError:
        # Raw ALSA devices (e.g. on a Pi) often only offer their native rate
        native = int(sd.query_devices(kind="input")["default_samplerate"])
        stream = sd.RawInputStream(
            samplerate=native,
            channels=1,
            dtype="int16",
            blocksize=round(AudioConfig.Chunk * native / AudioConfig.Rate),
            callback=resampling_callback(native),
        )
    stream.start()
    return stream
