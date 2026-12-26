import sounddevice as sd
import numpy as np
from constants import *
import queue
import pygame

pygame.init()
CHUNKS = queue.Queue()

def find_mic() -> int | None:
    """Index of the first input device whose name contains AudioConfig.DeviceName, or None for the system default."""
    if not AudioConfig.DeviceName:
        return None
    for index, device in enumerate(sd.query_devices()):
        if device["max_input_channels"] > 0 and AudioConfig.DeviceName.lower() in device["name"].lower():
            print(f"Using mic: {device['name']}")
            return index
    print(f"No mic matching '{AudioConfig.DeviceName}', using the default input")
    # ALSA devices already open in another program are missing here or show 0 inputs
    print(f"Devices PortAudio can see:\n{sd.query_devices()}")
    return None

def on_audio(indata, frames, time_info, status):
    CHUNKS.put(bytes(indata))

def converting_callback(native_rate: int, channel_count: int):
    """Callback that mixes channel_count channels down to mono and resamples native_rate audio to AudioConfig.Rate."""
    def callback(indata, frames, time_info, status):
        samples = np.frombuffer(indata, dtype=np.int16).astype(np.float32)
        samples = samples.reshape(-1, channel_count).mean(axis=1)  # many webcam mics are stereo-only
        if native_rate != AudioConfig.Rate:
            nOut = round(len(samples) * AudioConfig.Rate / native_rate)
            samples = np.interp(np.linspace(0, len(samples) - 1, nOut), np.arange(len(samples)), samples)
        CHUNKS.put(samples.astype(np.int16).tobytes())
    return callback

def open_mic() -> sd.RawInputStream:
    """Open and start the webcam mic; each callback puts a chunk of 16-bit mono audio at AudioConfig.Rate into CHUNKS."""
    device = find_mic()
    try:
        sd.check_input_settings(device=device, channels=1, dtype="int16", samplerate=AudioConfig.Rate)
        stream = sd.RawInputStream(
            device=device,
            samplerate=AudioConfig.Rate,
            channels=1,
            dtype="int16",
            blocksize=AudioConfig.Chunk,
            callback=on_audio,
        )
    except sd.PortAudioError:
        # Raw ALSA devices (like a webcam mic on a Pi) often only offer their native rate and channel count
        info = sd.query_devices(device, kind="input")
        native = int(info["default_samplerate"])
        channelCount = 1
        try:
            sd.check_input_settings(device=device, channels=1, dtype="int16", samplerate=native)
        except sd.PortAudioError:
            channelCount = info["max_input_channels"]
        stream = sd.RawInputStream(
            device=device,
            samplerate=native,
            channels=channelCount,
            dtype="int16",
            blocksize=round(AudioConfig.Chunk * native / AudioConfig.Rate),
            callback=converting_callback(native, channelCount),
        )
    stream.start()
    return stream
