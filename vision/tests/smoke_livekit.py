import numpy as np
import cv2
from livekit import rtc


def main():
    width = 640
    height = 480

    pixels = np.zeros((height, width, 4), dtype=np.uint8)
    pixels[:, :, 3] = 255

    frame = rtc.VideoFrame(
        width,
        height,
        rtc.VideoBufferType.RGBA,
        pixels.tobytes(),
    )

    rgba = np.frombuffer(frame.data, dtype=np.uint8)
    rgba = rgba.reshape((frame.height, frame.width, 4))

    rgb = cv2.cvtColor(rgba, cv2.COLOR_RGBA2RGB)
    bgr = cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGR)

    assert rgb.shape == (480, 640, 3)
    assert bgr.shape == (480, 640, 3)
    assert rgb.dtype == np.uint8

    print("LiveKit frame:", frame.width, "x", frame.height)
    print("Original shape:", rgba.shape)
    print("RGB shape:", rgb.shape)
    print("BGR shape:", bgr.shape)
    print("RGB bytes:", rgb.nbytes)
    print("LiveKit to OpenCV conversion: PASSED")


if __name__ == "__main__":
    main()
