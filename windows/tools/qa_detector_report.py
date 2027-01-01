"""Reproduce the Eyeblink8 blink-event report without camera, UI or audio.

    python tools/qa_detector_report.py DATASET --output report.json

DATASET contains 1.avi, 1.txt and 1.tag etc., or the original numbered
directories with one file of each type. Use --max-frames 50 for a smoke run.
Frame zero is the first decoded image. Use its .txt capture time, not AVI
presentation time. Only labeled frames can match, from the first frame of
an event through 150 ms after its last frame, inclusive. Timing covers every
decoded frame, including unannotated gaps that provide tracking context.
The report contains aggregate measurements only. No images are written.
"""
import argparse
from collections import Counter
from dataclasses import dataclass, field
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import time


CLIPS = (1, 2, 3, 4, 8, 9, 10, 11)
GRACE_SECONDS = .150


def source(root, clip, suffix):
    """Allow only regular files from this dataset, never a device or URL."""
    path = root / f"{clip}.{suffix}"
    if not path.is_file():
        paths = list((root / str(clip)).glob(f"*.{suffix}"))
        if len(paths) != 1:
            raise ValueError(f"Clip {clip} needs exactly one {suffix} file")
        path = paths[0]
    path = path.resolve(strict=True)
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError(f"Invalid {suffix} input for clip {clip}")
    if suffix == "avi":
        with path.open("rb") as stream:
            header = stream.read(12)
        if header[:4] != b"RIFF" or header[8:] != b"AVI ":
            raise ValueError(f"Clip {clip} is not an AVI file")
    return path


def timeline(root, clip, limit):
    times = []
    for line in source(root, clip, "txt").read_text(encoding="ascii").splitlines():
        index, raw = line.split()
        t = float(raw)
        if int(index) != len(times) or not math.isfinite(t) or (times and t <= times[-1]):
            raise ValueError(f"Bad timestamps for clip {clip}")
        times.append(t)
    labels = {}
    for line in source(root, clip, "tag").read_text(encoding="latin1").splitlines():
        if line[:1].isdigit():
            index, event, *_ = line.split(":")
            index = int(index)
            if index in labels or not 0 <= index < len(times):
                raise ValueError(f"Bad frame label for clip {clip}")
            labels[index] = int(event)
    if not times or not labels:
        raise ValueError(f"Empty annotations for clip {clip}")
    return times[:limit], labels


def score(times, labels, hits):
    """Each ID can be claimed once, including 150 ms after its last labeled frame."""
    events = {}
    for i in range(len(times)):
        blink = labels.get(i, -1)
        if blink >= 0:
            events[blink] = (events.get(blink, (i, i))[0], i)
    counts = Counter(labels=sum(i in labels for i in range(len(times))))
    for i in hits:
        if i not in labels:
            counts["ignored_hits"] += 1
            continue
        candidates = [key for key, (start, end) in events.items()
                      if start <= i and times[i] <= times[end] + GRACE_SECONDS + 1e-9]
        if candidates:
            nearest = min(candidates, key=lambda key: abs(events[key][1] - i))
            del events[nearest]
            counts["tp"] += 1
        else:
            counts["fp"] += 1
    counts["fn"] = len(events)
    return counts


@dataclass
class Measurements:
    counts: Counter = field(default_factory=Counter)
    states: Counter = field(default_factory=Counter)
    elapsed_ms: list = field(default_factory=list)
    cpu_seconds: float = 0.
    frame_cpu_ns: int = 0

    def include(self, other):
        self.counts.update(other.counts)
        self.states.update(other.states)
        self.elapsed_ms.extend(other.elapsed_ms)
        self.cpu_seconds += other.cpu_seconds
        self.frame_cpu_ns += other.frame_cpu_ns

    def summary(self):
        import numpy as np
        c = self.counts
        tp, fp, fn = c["tp"], c["fp"], c["fn"]
        n = len(self.elapsed_ms)
        def ratio(a, b):
            return round(a / b, 6) if b else None
        p50, p95 = np.percentile(self.elapsed_ms, [50, 95])
        return {
            "frames": n, "labeled_frames": c["labels"], "ignored_hits": c["ignored_hits"],
            "undecoded_tail_timestamps": c["tail"],
            "events": tp + fn, "tp": tp, "fp": fp, "fn": fn,
            "precision": ratio(tp, tp + fp), "recall": ratio(tp, tp + fn),
            "f1": ratio(2 * tp, 2 * tp + fp + fn),
            "states": dict(self.states), "mesh_refreshed": c["mesh_refreshed"],
            "mesh_reported_frames": c["mesh_reported"],
            "mesh_refresh_fraction": ratio(c["mesh_refreshed"], c["mesh_reported"]),
            "frame_ms_mean": round(sum(self.elapsed_ms) / n, 4),
            "frame_ms_p50": round(float(p50), 4), "frame_ms_p95": round(float(p95), 4),
            "frame_cpu_ms_mean": round(self.frame_cpu_ns / (n * 1e6), 4),
            "process_cpu_seconds": round(self.cpu_seconds, 6),
            "process_cpu_ms_per_frame": round(self.cpu_seconds * 1000 / n, 4),
        }


def measure(root, clip, limit):
    import cv2
    from blink_detector import BlinkDetector
    times, labels = timeline(root, clip, limit)
    video = source(root, clip, "avi")
    # Force the file decoder and pass only the absolute, validated AVI path.
    reader = cv2.VideoCapture(str(video), cv2.CAP_FFMPEG)
    try:
        if not reader.isOpened():
            raise ValueError(f"Cannot decode clip {clip} with OpenCV FFmpeg")
        detector = BlinkDetector()
        result, hits = Measurements(), []
        try:
            cpu_start = time.process_time()
            for i, stamp in enumerate(times):
                ok, frame = reader.read()
                if not ok:
                    # The original AVIs can end 49 frames before their .txt
                    # timelines. Accept only an entirely unlabeled suffix.
                    if i <= max(labels):
                        missing = sum(index >= i for index in labels)
                        raise ValueError(f"Clip {clip} ended at frame {i} before "
                                         f"{missing} annotated frames could be decoded")
                    result.counts["tail"] = len(times) - i
                    break
                cpu = time.process_time_ns()
                start = time.perf_counter_ns()
                _, blink, _, debug = detector.process_frame(frame, now=stamp, draw=False)
                result.elapsed_ms.append((time.perf_counter_ns() - start) / 1e6)
                result.frame_cpu_ns += time.process_time_ns() - cpu
                result.states[detector.eye_state.value] += 1
                if "mesh_refreshed" in debug:
                    result.counts["mesh_reported"] += 1
                    result.counts["mesh_refreshed"] += int(bool(debug["mesh_refreshed"]))
                if blink:
                    hits.append(i)
            result.cpu_seconds = time.process_time() - cpu_start
            if limit is None and not result.counts["tail"] and reader.grab():
                raise ValueError(f"Clip {clip} contains frames without timestamps")
        finally:
            detector.release()
    finally:
        reader.release()
    result.counts.update(score(times[:len(result.elapsed_ms)], labels, hits))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--max-frames", type=int, help="Limit each clip to the first N frames")
    parser.add_argument("--threshold", type=float, default=.75)
    args = parser.parse_args()
    if args.max_frames is not None and args.max_frames < 1:
        parser.error("--max-frames must be positive")
    if not 0 < args.threshold < 1:
        parser.error("--threshold must be between zero and one")
    if args.output.suffix.lower() != ".json":
        parser.error("--output must name a JSON file")
    root = args.dataset.resolve(strict=True)
    if not root.is_dir() or root.drive.startswith(("//", "\\\\")):
        parser.error("A local dataset directory is required")

    if (root / "eyeblink8").is_dir():
        root = (root / "eyeblink8").resolve(strict=True)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    with tempfile.TemporaryDirectory() as profile:
        os.environ["DRYLESS_DATA_DIR"] = profile
        import config
        import cv2
        from capture_policy import limit_opencv_threads
        limit_opencv_threads()
        config.BLINK_RATIO_THRESHOLD = args.threshold
        config.MIN_CLOSED_MS = config.MIN_CLOSED_FRAMES = 0
        config.PROCESS_EVERY_N_FRAMES = 1
        config.CAMERA_ENABLED_ON_START = config.SOUND_ENABLED = False
        report = {
            "dataset": "Eyeblink8", "max_frames_per_clip": args.max_frames,
            "threshold": args.threshold, "min_closed_ms": 0, "min_closed_frames": 0,
            "process_every_n_frames": 1, "grace_ms": round(GRACE_SECONDS * 1000),
            "matching": ("Use zero-based decoded frame numbers and capture timestamps. "
                         "Match labeled hits once per ID from event start through end + 150 ms."),
            "opencv": cv2.__version__, "mediapipe": version("mediapipe"),
            "timing": "frame_* covers process_frame only. process_cpu_* also includes decoding.",
            "clips": {},
        }
        total = Measurements()
        for clip in CLIPS:
            sample = measure(root, clip, args.max_frames)
            report["clips"][str(clip)] = sample.summary()
            total.include(sample)
        report["summary"] = total.summary()
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print(json.dumps(report["summary"]))


if __name__ == "__main__":
    main()
