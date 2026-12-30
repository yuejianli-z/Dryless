"""Monotonic, exposure-weighted blink windows shared by live and minute views."""
from collections import deque
from dataclasses import dataclass
import math

WINDOW_SECONDS = 60.0
MIN_VALID_SECONDS = 30.0
MAX_SAMPLE_GAP = 1.0


def frequency(blinks, valid_seconds):
    return blinks * 60.0 / valid_seconds if valid_seconds >= MIN_VALID_SECONDS else None


@dataclass(frozen=True)
class Minute:
    index: int
    blinks: int
    valid_seconds: float


class BlinkWindows:
    """Rolling (now-60, now] events and fixed [start, end) minute buckets.

    Only intervals with two valid endpoints, at most one second apart, count
    as exposure. Missing tracking is never treated as a recorded zero.
    """
    def __init__(self, start):
        self.start = float(start)
        self.previous = None
        self.previous_valid = False
        self.events = deque()
        self.spans = deque()
        self.buckets = {}
        self.next_minute = 0

    def _minute_index(self, now):
        # Absolute edges are authoritative. Subtraction can round to either side
        # at the very same edge, even for normal monotonic clock readings.
        i = int((now - self.start) // WINDOW_SECONDS)
        if now >= self.start + (i + 1) * WINDOW_SECONDS:
            return i + 1
        if i and now < self.start + i * WINDOW_SECONDS:
            return i - 1
        return i

    def sample(self, now, valid, blinked):
        now = float(now)
        if not math.isfinite(now) or now < self.start or (self.previous is not None and now < self.previous):
            raise ValueError('Samples must have finite, monotonic times')
        continuous = (self.previous is not None and valid and self.previous_valid
                      and 0 < now-self.previous <= MAX_SAMPLE_GAP)
        current = self._minute_index(now)
        if continuous:
            begin = self.previous
            # Keep one interval per tracking run, not one per video frame.
            if self.spans and self.spans[-1][1] == begin:
                self.spans[-1] = (self.spans[-1][0], now)
            else:
                self.spans.append((begin, now))
            # A valid sample gap is at most one second, so it crosses at most
            # one minute boundary. Avoid a floating-point progress loop.
            previous_bucket = self.next_minute
            if previous_bucket != current:
                edge = self.start + current * WINDOW_SECONDS
                self.buckets.setdefault(previous_bucket, [0, 0.0])[1] += edge - begin
                begin = edge
            if begin < now:
                self.buckets.setdefault(current, [0, 0.0])[1] += now - begin
            if blinked:
                self.events.append(now)
                self.buckets.setdefault(current, [0, 0.0])[0] += 1
        completed = []
        while self.next_minute < current:
            count, exposure = self.buckets.pop(self.next_minute, [0, 0.0])
            completed.append(Minute(self.next_minute, count, min(60., exposure)))
            self.next_minute += 1
        self.previous, self.previous_valid = now, bool(valid)
        cutoff = now-WINDOW_SECONDS
        while self.events and self.events[0] <= cutoff:
            self.events.popleft()
        while self.spans and self.spans[0][1] <= cutoff:
            self.spans.popleft()
        exposure = min(60., sum(end-max(begin, cutoff) for begin, end in self.spans))
        return {
            'rate': frequency(len(self.events), exposure),
            'valid_seconds': exposure,
            'blinks': len(self.events),
            'completed': completed,
        }
