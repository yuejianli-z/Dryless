"""Optional developer benchmark for the packaged arm64 app.

Same AVI decoder, capture timestamps and event matching as Windows e248085
tools/qa_detector_report.py. No image files created. The packaged app itself
does not depend on this script, Python or OpenCV.
"""
import struct
import subprocess
import argparse
from collections import Counter
from dataclasses import dataclass, field
import json
import math
import os
from pathlib import Path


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
    frame_cpu_ns: int = 0

    def include(self, other):
        self.counts.update(other.counts)
        self.states.update(other.states)
        self.elapsed_ms.extend(other.elapsed_ms)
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
        }


def measure(root, clip, limit, binary, threshold):
    import cv2
    times, labels = timeline(root, clip, limit)
    video = source(root, clip, "avi")
    reader = cv2.VideoCapture(str(video), cv2.CAP_FFMPEG)
    result, hits = Measurements(), []
    try:
        if not reader.isOpened():
            raise ValueError(f"Cannot decode clip {clip}")
        with subprocess.Popen([str(binary), "--replay-bgra", str(threshold)],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
            try:
                for i, stamp in enumerate(times):
                    ok, frame = reader.read()
                    if not ok:
                        if i <= max(labels):
                            raise ValueError(f"Clip {clip} missing labeled frames after {i}")
                        result.counts["tail"] = len(times) - i
                        break
                    height, width = frame.shape[:2]
                    proc.stdin.write(struct.pack("<IId", width, height, stamp))
                    proc.stdin.write(cv2.cvtColor(frame, cv2.COLOR_BGR2BGRA).tobytes())
                    proc.stdin.flush()
                    state, hit, mesh, elapsed, cpu, quality, left, right = proc.stdout.readline().split()
                    result.elapsed_ms.append(float(elapsed))
                    result.frame_cpu_ns += int(cpu)
                    result.states[state.decode()] += 1
                    result.counts["mesh_reported"] += 1
                    result.counts["mesh_refreshed"] += int(mesh)
                    if int(hit):
                        hits.append(i)
                if limit is None and not result.counts["tail"] and reader.grab():
                    raise ValueError(f"Clip {clip} contains extra frames")
            finally:
                proc.stdin.close()
            if proc.wait():
                raise RuntimeError("App detector failed")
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
    parser.add_argument("--app", required=True, type=Path)
    parser.add_argument("--windows", type=Path, help="Windows QA report for the same dataset")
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
    import cv2
    cv2.setNumThreads(1)
    binary = (args.app / "Contents/MacOS/DrylessMac").resolve(strict=True)
    report = {
        "dataset": "Eyeblink8", "max_frames_per_clip": args.max_frames,
        "threshold": args.threshold, "min_closed_ms": 0, "min_closed_frames": 0,
        "process_every_n_frames": 1, "grace_ms": round(GRACE_SECONDS * 1000),
        "matching": ("Use zero-based decoded frame numbers and capture timestamps. "
                     "Match labeled hits once per ID from event start through end + 150 ms."),
        "opencv": cv2.__version__, "mediapipe": "0.10.33",
        "timing": "FrameAnalyzer only, excluding decoding and transport.",
        "clips": {},
    }
    total = Measurements()
    for clip in CLIPS:
        sample = measure(root, clip, args.max_frames, binary, args.threshold)
        report["clips"][str(clip)] = sample.summary()
        total.include(sample)
    report["summary"] = total.summary()
    if args.windows:
        windows = json.loads(args.windows.read_text(encoding="utf8"))
        keys = ("threshold", "grace_ms", "min_closed_ms", "min_closed_frames",
                "process_every_n_frames", "max_frames_per_clip")
        if any(windows[k] != report[k] for k in keys):
            raise ValueError("Windows settings differ")
        for clip, sample in report["clips"].items():
            if any(sample[k] != windows["clips"][clip][k] for k in ("frames", "events", "labeled_frames")):
                raise ValueError(f"Clip {clip} differs")
        report["mac_minus_windows"] = {
            k: report["summary"][k] - windows["summary"][k] for k in ("tp", "fp", "fn", "mesh_refreshed")
        }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf8") as output:
        print(json.dumps(report, indent=2, allow_nan=False), file=output)
    print(json.dumps(report["summary"]))


if __name__ == "__main__":
    main()
