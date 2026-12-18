"""Measure one diary video POST. Requires curl 8.10 or later."""

import argparse
import getpass
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.parse import urlsplit
from uuid import UUID


PROBE_CHILD_ID = UUID(int=0)
ACTIVITY = {
    "id": "g0-9",
    "title": "Kiểm thử thời gian tải video",
    "group": "gross_motor",
    "ageFromMonths": 20,
    "ageToMonths": 30,
    "guide": [],
}


def measure(base_url, child_id, video, token):
    path = video.as_posix().replace('"', '\\"')
    command = [
        "curl", "-q", "--config", "-", "--silent", "--show-error",
        "--http1.1", "--max-time", "180", "--output", os.devnull,
        "--write-out", "%{json}", "--user-agent", "TrackChildrenMobile/1.0",
        "--header", "Expect:",
        "--form-string", "activity=" + json.dumps(ACTIVITY),
        "--form-string", "consent=true",
        "--form-string", "note=Upload timing test",
        "--form", f'video=@"{path}";filename=timing-test.mp4;type=video/mp4',
        f"{base_url}/children/{child_id}/diary/video-insights",
    ]
    config = f'header = "Authorization: Bearer {token}"\n' if token else ""
    result = subprocess.run(command, input=config, text=True, capture_output=True)
    if not result.stdout:
        raise RuntimeError(result.stderr.strip() or "curl returned no measurements")
    metrics = json.loads(result.stdout)
    if "time_posttransfer" not in metrics:
        raise RuntimeError("curl 8.10 or later is required for time_posttransfer")

    size = video.stat().st_size
    sent = metrics["size_upload"]
    ready = metrics["time_pretransfer"]
    upload_finished = metrics["time_posttransfer"]
    first_byte = metrics["time_starttransfer"]
    status = metrics["http_code"]
    print(f"HTTP {status} | payload {size:,} bytes | multipart sent {sent:,} bytes")
    print(f"Connection ready: {ready:.3f} s")
    if upload_finished and sent >= size:
        upload_duration = upload_finished - ready
        print(f"Client upload: {upload_duration:.3f} s")
        if upload_duration > 0:
            print(f"Upload rate: {sent * 8 / upload_duration / 1_000_000:.2f} Mbit/s")
        if first_byte >= upload_finished:
            print(f"Wait after upload to first response byte: {first_byte - upload_finished:.3f} s")
    else:
        print("Client did not finish sending the payload.")
    if first_byte:
        print(f"Time to first response byte: {first_byte:.3f} s")
    print(f"Total: {metrics['time_total']:.3f} s")

    expected = 202 if token else 401
    if result.returncode or sent < size or not upload_finished or status != expected:
        raise RuntimeError(result.stderr.strip() or f"Expected a complete upload and HTTP {expected}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--video", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--probe", action="store_true", help="Send a same-size, zero-filled payload without auth")
    mode.add_argument("--child-id", type=UUID, help="Make one real AI submission for a test profile")
    args = parser.parse_args()
    base_url = args.base_url.rstrip("/")
    url = urlsplit(base_url)
    if url.scheme != "https" and not (url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1", "::1"}):
        parser.error("Use HTTPS for a remote server or HTTP for localhost")
    if not url.hostname or url.username or url.password or url.query or url.fragment:
        parser.error("Invalid API base URL")
    video = args.video.resolve()
    if not video.is_file() or not video.stat().st_size or video.suffix.lower() != ".mp4":
        parser.error("--video must be a nonempty MP4 file")

    try:
        if args.probe:
            print("Probe mode: sending a same-size synthetic payload without authentication.", flush=True)
            with tempfile.TemporaryDirectory() as directory:
                payload = Path(directory) / "probe.mp4"
                with payload.open("wb") as file:
                    file.truncate(video.stat().st_size)
                measure(base_url, PROBE_CHILD_ID, payload, token=None)
        else:
            print("Authenticated mode: submitting one video to the AI queue.", flush=True)
            token = os.getenv("TRACK_CHILDREN_BENCH_TOKEN") or getpass.getpass("Test access token: ")
            if not re.fullmatch(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+){2}", token):
                parser.error("Expected a JWT access token")
            measure(base_url, args.child_id, video, token)
    except (OSError, RuntimeError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
