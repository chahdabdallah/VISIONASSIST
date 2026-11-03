"""Standalone test utility. Synthetic mode uses no LiveKit credentials or network."""
import argparse
import asyncio
import json
import os
from datetime import datetime, timezone
from uuid import UUID, uuid4

import numpy as np

from vision.ingestion.frame_buffer import FrameBuffer
from vision.storage.models import FrameCandidate


async def synthetic(args):
    session_id = UUID(args.session_id) if args.session_id else uuid4()
    buffer = FrameBuffer(max_size=args.queue_size)
    print(f"TEST ONLY: synthetic session={session_id}, buffer={args.queue_size}")
    try:
        for index in range(args.frames):
            image = np.zeros((args.height, args.width, 3), dtype=np.uint8)
            image[:, :, 0] = index % 256
            now = datetime.now(timezone.utc)
            await buffer.put(FrameCandidate(
                session_id=session_id, received_at=now,
                image=image, width=args.width, height=args.height,
                source_participant=f"camera_{session_id}", track_sid="synthetic-camera",
            ))
            print(json.dumps({"frame": index + 1, "width": args.width,
                              "height": args.height, "queue_depth": buffer.size,
                              "dropped": buffer.dropped_frames, "received_at": now.isoformat()}))
            await asyncio.sleep(args.interval)
    finally:
        buffer.clear()
        buffer.close()
        print("Synthetic test stopped, buffer cleared")


async def live(args):
    from vision.ingestion.livekit_subscriber import LiveKitSubscriber
    session_id = UUID(args.session_id)
    token = os.environ.get("VISION_LIVEKIT_WORKER_TOKEN", "")
    url = os.environ.get("VISION_LIVEKIT_URL", "")
    if not token or not url:
        raise RuntimeError("VISION_LIVEKIT_URL and VISION_LIVEKIT_WORKER_TOKEN must be supplied by trusted backend coordination")
    buffer = FrameBuffer(max_size=args.queue_size)
    subscriber = LiveKitSubscriber(
        session_id=session_id, buffer=buffer, server_url=url,
        participant_identity=f"vision_{session_id}",
        frame_rate_limit=2.0,
    )
    try:
        await subscriber.connect(token)
        while True:
            frame = await buffer.get()
            try:
                print(json.dumps({"session_id": str(frame.session_id),
                                  "width": frame.width, "height": frame.height,
                                  "track_sid": frame.track_sid,
                                  "received_at": frame.received_at.isoformat(),
                                  "health": subscriber.get_health()}))
            finally:
                buffer.task_done()
    finally:
        await subscriber.disconnect()


def main():
    parser = argparse.ArgumentParser(description="VISIONASSIST ingestion smoke test")
    parser.add_argument("--mode", choices=("synthetic", "live"), default="synthetic")
    parser.add_argument("--session-id", help="Backend-issued UUID; required for live")
    parser.add_argument("--frames", type=int, default=5)
    parser.add_argument("--width", type=int, default=640)
    parser.add_argument("--height", type=int, default=480)
    parser.add_argument("--queue-size", type=int, default=30)
    parser.add_argument("--interval", type=float, default=0.01)
    args = parser.parse_args()
    if args.frames < 1 or args.width < 1 or args.height < 1 or args.queue_size < 1 or args.interval < 0:
        parser.error("Frames, dimensions and queue size must be positive; interval must not be negative")
    if args.mode == "live" and not args.session_id:
        parser.error("--session-id is required in live mode")
    try:
        asyncio.run(synthetic(args) if args.mode == "synthetic" else live(args))
    except KeyboardInterrupt:
        print("Stopped by user")


if __name__ == "__main__":
    main()
