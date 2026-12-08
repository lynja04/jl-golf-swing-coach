"""Hand finished Kinovea recordings to the local swing coach."""

import argparse
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
import time

VIDEO_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".wmv"}
COACH = Path(__file__).with_name("coach.py")


def signature(path):
    info = path.stat()
    return info.st_size, info.st_mtime_ns


def probe(ffprobe, clip):
    result = subprocess.run(
        [ffprobe, "-v", "error", "-count_frames", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,avg_frame_rate,nb_read_frames:format=duration",
         "-of", "json", str(clip)],
        check=True, capture_output=True, text=True,
    )
    info = json.loads(result.stdout)
    stream = info["streams"][0]
    stream["decoded_frames"] = int(stream["nb_read_frames"])
    stream["reported_fps"] = float(Fraction(stream["avg_frame_rate"]))
    duration = float(info["format"]["duration"])
    stream["duration_seconds"] = duration
    stream["decoded_frames_per_second"] = stream["decoded_frames"] / duration
    return stream


def write_json(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def announce(message):
    print(message, flush=True)


class Watcher:
    def __init__(self, args):
        self.args = args
        self.observed = {}
        self.finished = set()
        self.retry_after = {}
        self.queued = set()

    def stable(self, path, now):
        current = signature(path)
        previous, since = self.observed.setdefault(path, (current, now))
        if previous != current:
            self.observed[path] = (current, now)
            return None
        if current[0] and now - since >= self.args.settle:
            return current
        return None

    def prepare(self, clip, job):
        prep = job / "checkpoints"
        if not self.args.position_script or prep.exists():
            return
        # Build in a temporary directory so a partially decoded set is never offered for review.
        temporary = Path(tempfile.mkdtemp(prefix="preparing-", dir=job))
        try:
            env = os.environ.copy()
            env["PATH"] = str(Path(self.args.ffmpeg).resolve().parent) + os.pathsep + env["PATH"]
            subprocess.run(
                [sys.executable, str(self.args.position_script), "prepare", str(clip), str(temporary)],
                env=env, check=True,
            )
            shutil.rmtree(temporary / "frames")
            temporary.replace(prep)
        finally:
            if temporary.exists():
                shutil.rmtree(temporary)

    def process(self, clip, source_signature, sidecar, sidecar_signature, job):
        args = self.args
        job.mkdir(parents=True, exist_ok=True)
        info_path = job / "capture.json"
        if info_path.exists():
            info = json.loads(info_path.read_text(encoding="utf-8"))
        else:
            info = probe(args.ffprobe, clip)
            if signature(clip) != source_signature:
                return
            info["clip"] = str(clip)
            info["fps_below_expected"] = info["decoded_frames_per_second"] < args.expected_fps * 0.95
            write_json(info_path, info)
            announce(f"{clip.name}: {info['decoded_frames']} decoded frames, "
                     f"{info['decoded_frames_per_second']:.1f} frames/s"
                     + (" (below target)" if info["fps_below_expected"] else ""))
        if sidecar_signature is None:
            if job not in self.queued:
                self.prepare(clip, job)
                announce(f"Waiting for verified checkpoints: {sidecar}")
                self.queued.add(job)
            return
        digest = hashlib.sha256(sidecar.read_bytes()).hexdigest()[:12]
        report = job / f"review-{digest}.md"
        if not report.exists():
            temporary = report.with_suffix(".tmp")
            subprocess.run([
                sys.executable, str(COACH), str(clip), str(sidecar),
                "--analyzer", str(args.analyzer), "--ffmpeg", args.ffmpeg,
                "--ball-side", args.ball_side, "--output", str(temporary),
            ], check=True)
            if signature(clip) == source_signature and signature(sidecar) == sidecar_signature:
                temporary.replace(report)
            else:
                temporary.unlink(missing_ok=True)
                return
        announce(f"Review ready: {report}")
        self.finished.add((clip, source_signature, sidecar_signature))

    def scan(self):
        now = time.monotonic()
        for clip in sorted(self.args.inbox.iterdir()):
            if not clip.is_file() or clip.suffix.lower() not in VIDEO_EXTENSIONS:
                continue
            sidecar = clip.with_name(clip.name + ".positions.json")
            try:
                source_signature = self.stable(clip, now)
                sidecar_signature = self.stable(sidecar, now) if sidecar.exists() else None
                if not source_signature:
                    continue
                key = (clip, source_signature, sidecar_signature)
                if key in self.finished or now < self.retry_after.get(key, 0):
                    continue
                job = self.args.reviews / f"{clip.name}-{source_signature[1]}"
                try:
                    self.process(clip, source_signature, sidecar, sidecar_signature, job)
                except (OSError, ValueError, KeyError, IndexError, subprocess.CalledProcessError) as exc:
                    self.retry_after[key] = now + 15
                    announce(f"{clip.name}: {exc}. Retrying in 15 seconds.")
            except FileNotFoundError:
                continue


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inbox", type=Path, required=True)
    parser.add_argument("--reviews", type=Path, required=True)
    parser.add_argument("--analyzer", type=Path, required=True)
    parser.add_argument("--position-script", type=Path, help="Optional golf-p-positions swing.py for contact sheets")
    parser.add_argument("--ball-side", choices=("left", "right"), required=True)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--ffprobe", default="ffprobe")
    parser.add_argument("--settle", type=float, default=3)
    parser.add_argument("--expected-fps", type=float, default=120)
    args = parser.parse_args()
    if args.settle < 1 or args.expected_fps <= 0:
        parser.error("Use a settle time of at least 1 second and a positive frame rate.")
    if not (args.analyzer / "analyzer" / "pose.py").is_file():
        parser.error("--analyzer must point to the golf-swing-analyzer checkout.")
    if args.position_script and not args.position_script.is_file():
        parser.error("--position-script must point to an existing swing.py.")
    args.inbox = args.inbox.resolve()
    args.reviews = args.reviews.resolve()
    args.inbox.mkdir(parents=True, exist_ok=True)
    args.reviews.mkdir(parents=True, exist_ok=True)
    watcher = Watcher(args)
    announce(f"Watching {args.inbox}. Press Ctrl+C to stop.")
    try:
        while True:
            watcher.scan()
            time.sleep(1)
    except KeyboardInterrupt:
        return


if __name__ == "__main__":
    main()
