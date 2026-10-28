"""Local AI smoke demo. Inputs and generated audio stay outside Git."""

import argparse
import base64
import json
import os
import time
import urllib.request
import wave
from pathlib import Path

import numpy as np
from faster_whisper import WhisperModel
from faster_whisper.audio import decode_audio
from faster_whisper.vad import VadOptions, get_speech_timestamps
from piper import PiperVoice


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio", type=Path, required=True)
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--language", choices=["en", "fr"], required=True)
    args = parser.parse_args()

    for path in (args.audio, args.image):
        if not path.is_file():
            raise SystemExit(f"Input file not found: {path}")
        if path.stat().st_size > 10 * 1024 * 1024:
            raise SystemExit("Input file exceeds the 10 MiB demo limit.")

    models = Path(os.environ["USERPROFILE"]) / "Desktop" / "VISIONASSIST-ai-models"
    outputs = models / "demo-output"
    outputs.mkdir(exist_ok=True)
    total_start = time.perf_counter()

    try:
        audio = decode_audio(str(args.audio), sampling_rate=16000)
    except Exception as exc:
        raise SystemExit(
            f"Audio decoding failed ({type(exc).__name__}). "
            "Provide a valid supported audio recording."
        ) from None
    if not audio.size or not np.isfinite(audio).all():
        raise SystemExit("Empty or invalid audio.")

    if audio.size > 30 * 16000:
        raise SystemExit("Audio exceeds the 30-second demo limit.")

    if not get_speech_timestamps(audio, VadOptions()):
        print("NO_SPEECH: no question sent to the image model.")
        return

    # Save a mono PCM16 WAV representation without changing the source.
    normalized = outputs / f"input-{args.language}.wav"
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2")
    with wave.open(str(normalized), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(pcm.tobytes())

    start = time.perf_counter()
    stt = WhisperModel(
        str(models / "whisper-small"),
        device="cpu",
        compute_type="int8",
        local_files_only=True,
    )
    segments, _ = stt.transcribe(
        str(normalized),
        language=args.language,
        vad_filter=True,
        beam_size=5,
    )
    question = " ".join(segment.text.strip() for segment in segments)
    print(f"STT including load: {time.perf_counter() - start:.2f} s")
    del stt

    if not question:
        print("NO_TRANSCRIPT: no question sent to the image model.")
        return

    print("Recognized question:", question, flush=True)

    language = "English" if args.language == "en" else "French"
    payload = {
        "model": "qwen2.5vl:3b",
        "prompt": (
            f"Respond in {language}. Use two short labeled lines: "
            "'Visible evidence' and 'Unknown or unverified', "
            "translating those labels into the response language. "
            "Answer the question using only what the image establishes. "
            "Read visible text exactly when relevant. "
            "Explicitly identify any location or assumption in the question "
            "that the image does not establish. Do not present it as fact. "
            "If evidence is missing, say unknown. Do not claim a route is safe. "
            f"Question: {question}"
        ),
        "images": [base64.b64encode(args.image.read_bytes()).decode("ascii")],
        "stream": False,
        "keep_alive": "15m",
        "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 120},
    }
    request = urllib.request.Request(
        "http://127.0.0.1:11434/api/generate",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )

    start = time.perf_counter()
    print("Waiting for image answer...", flush=True)
    with urllib.request.urlopen(request, timeout=600) as response:
        result = json.load(response)

    answer = result.get("response", "").strip()
    if not answer or result.get("done_reason") == "length":
        raise RuntimeError("Empty or truncated image answer; speech not generated.")

    print(f"VLM: {time.perf_counter() - start:.2f} s")
    print("Answer:", answer, flush=True)

    voice_name = (
        "en_US-ljspeech-medium"
        if args.language == "en"
        else "fr_FR-mls-medium"
    )
    start = time.perf_counter()
    voice = PiperVoice.load(str(models / "piper" / f"{voice_name}.onnx"))
    output = outputs / f"answer-{args.language}.wav"
    with wave.open(str(output), "wb") as wav:
        voice.synthesize_wav(answer, wav)

    print(f"TTS including load: {time.perf_counter() - start:.2f} s")
    print(f"Total: {time.perf_counter() - total_start:.2f} s")
    print("Generated audio:", output)


def run_single_demo():
    """Windows process lock, released automatically on process exit."""
    import msvcrt
    import tempfile

    lock_path = Path(tempfile.gettempdir()) / "visionassist-ai-smoke.lock"

    with lock_path.open("a+b") as lock:
        lock.seek(0, 2)
        if lock.tell() == 0:
            lock.write(b"0")
            lock.flush()
        lock.seek(0)

        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise SystemExit(
                "Another AI smoke demo is running. Wait for it to finish."
            ) from None

        try:
            main()
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


if __name__ == "__main__":
    run_single_demo()
