import sys
import threading
import time
from pathlib import Path
from constants import CameraConfig

try:
    import cv2
except ImportError:  # opencv isn't installed
    cv2 = None

def _find_device() -> str | int:
    """The configured webcam, else the first USB webcam by its stable /dev/v4l path, else index 0."""
    if CameraConfig.Device is not None:
        return CameraConfig.Device
    byId = Path("/dev/v4l/by-id")
    if byId.is_dir():
        # index0 is the actual video stream; index1 is usually metadata
        webcams = sorted(byId.glob("*-video-index0"))
        if webcams:
            return str(webcams[0])
    return 0

def open_camera():
    """Open the webcam, or return None if there isn't one so the chatbot can run without it."""
    if cv2 is None:
        print("Camera unavailable: opencv is not installed")
        return None
    device = _find_device()
    backend = cv2.CAP_V4L2 if sys.platform.startswith("linux") else cv2.CAP_ANY
    camera = cv2.VideoCapture(device, backend)
    if not camera.isOpened():
        print(f"Camera unavailable: couldn't open {device}")
        camera.release()
        return None
    # MJPG lets USB webcams send full resolution without saturating the bus
    camera.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    camera.set(cv2.CAP_PROP_FRAME_WIDTH, CameraConfig.Width)
    camera.set(cv2.CAP_PROP_FRAME_HEIGHT, CameraConfig.Height)
    camera.set(cv2.CAP_PROP_BUFFERSIZE, 1)  # keep the newest frame, not a stale one
    return camera

def take_photo(camera, photo_path: Path) -> bool:
    """Save a frame to photo_path, then release the webcam. A stalled webcam fails after a timeout instead of hanging."""
    result = {"saved": False}

    def capture():
        try:
            # throw away frames while auto-exposure and white balance settle
            warmupUntil = time.monotonic() + CameraConfig.WarmupSeconds
            while time.monotonic() < warmupUntil:
                camera.read()
            ok, frame = camera.read()
            if ok and frame is not None:
                result["saved"] = cv2.imwrite(str(photo_path), frame)
            else:
                print("Photo failed: the webcam returned no frame")
        except Exception as err:
            print(f"Photo failed: {err}")
        finally:
            # released here, not by the caller, so it never happens while a read is still running
            camera.release()

    worker = threading.Thread(target=capture, daemon=True)
    worker.start()
    worker.join(CameraConfig.WarmupSeconds + CameraConfig.Timeout)
    if worker.is_alive():
        print("Photo failed: the webcam stopped responding")
        return False
    return result["saved"]
