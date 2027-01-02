"""Monotonic, exposure-weighted blink windows shared by live and minute views."""
from collections import deque
from dataclasses import dataclass
import math

from blink_motion import OpenEyeClock

WINDOW_SECONDS = 60.0
MIN_VALID_SECONDS = 30.0
MAX_SAMPLE_GAP = 1.0
_LOWER = MIN_VALID_SECONDS - 1e-8
_UPPER = MIN_VALID_SECONDS + 1e-8


def normalized_exposure(seconds):
    # Compare the endpoints directly: subtracting 30 first can round the
    # distance at either endpoint to slightly more than 1e-8.
    return MIN_VALID_SECONDS if _LOWER <= seconds <= _UPPER else seconds


def frequency(blinks, valid_seconds):
    valid_seconds = normalized_exposure(valid_seconds)
    return blinks * 60.0 / valid_seconds if valid_seconds >= MIN_VALID_SECONDS else None


@dataclass(frozen=True)
class Minute:
    index: int
    blinks: int
    valid_seconds: float


class _WindowAccumulator:
    """Rolling (now-60, now] events and fixed [start, end) minute buckets."""

    def __init__(self, start):
        self.start = float(start)
        self.previous = None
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

    def _check_time(self, now):
        now = float(now)
        if not math.isfinite(now) or now < self.start or (self.previous is not None and now < self.previous):
            raise ValueError('Samples must have finite, monotonic times')
        return now

    def _record(self, now, begin, blinked):
        current = self._minute_index(now)
        if begin is not None and begin < now:
            # Keep one interval per tracking run, not one per video frame.
            if self.spans and self.spans[-1][1] == begin:
                self.spans[-1] = (self.spans[-1][0], now)
            else:
                self.spans.append((begin, now))
            # Even a deferred short closure crosses at most one minute edge.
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
            seconds = normalized_exposure(min(WINDOW_SECONDS, exposure))
            completed.append(Minute(self.next_minute, count, seconds))
            self.next_minute += 1
        return self._snapshot(now, completed)

    def _snapshot(self, now, completed):
        cutoff = now-WINDOW_SECONDS
        while self.events and self.events[0] <= cutoff:
            self.events.popleft()
        while self.spans and self.spans[0][1] <= cutoff:
            self.spans.popleft()
        if len(self.spans) == 1:
            begin, end = self.spans[0]
            exposure = end - max(begin, cutoff)
        else:
            exposure = sum(end-max(begin, cutoff) for begin, end in self.spans)
        exposure = normalized_exposure(min(WINDOW_SECONDS, exposure))
        return {
            'rate': frequency(len(self.events), exposure),
            'valid_seconds': exposure,
            'blinks': len(self.events),
            'completed': completed,
        }


class BlinkWindows(_WindowAccumulator):
    """Count intervals with two valid endpoints at most one second apart."""

    def __init__(self, start):
        super().__init__(start)
        self.previous_valid = False

    def sample(self, now, valid, blinked):
        now = self._check_time(now)
        continuous = (self.previous is not None and valid and self.previous_valid
                      and 0 < now-self.previous <= MAX_SAMPLE_GAP)
        begin = self.previous if continuous else None
        self.previous, self.previous_valid = now, bool(valid)
        return self._record(now, begin, continuous and blinked)


class ObservedBlinkWindows(_WindowAccumulator):
    """Count observed time, including short closures between trusted open eyes.

    Hold the last open timestamp until reopening confirms a short closure.
    Rest, tracking loss or a capture stall discards the entire pending interval.
    A confirmed blink belongs to the minute in which the eyes reopen.
    """

    def __init__(self, start):
        super().__init__(start)
        self._last_open = self._closed_at = None
        self._armed = False

    def sample(self, now, state, blinked):
        now = self._check_time(now)
        previous = self.previous
        self.previous = now
        stalled = previous is not None and now - previous > OpenEyeClock.MAX_SPAN
        rested = (self._closed_at is not None
                  and now - self._closed_at >= OpenEyeClock.REST - 1e-9)
        if stalled or rested:
            self._armed = False
            self._last_open = None
        if state in ('closed', 'opening') and self._armed:
            if self._closed_at is None:
                self._closed_at = now
            if self._last_open is None:
                return self._record(now, None, False)
            # Expire old observations on time, but wait to seal any minute
            # that could still gain exposure if this is a short blink.
            return self._snapshot(now, [])

        self._closed_at = None
        if state != 'open':
            # An uncertain pose breaks exposure, but the detector can still
            # confirm a blink on reopening, even after intervening CLOSED frames.
            self._last_open = None
            if state != 'unknown':
                self._armed = False
            return self._record(now, None, False)

        begin = self._last_open
        event = blinked and self._armed and now > previous
        self._armed = True
        self._last_open = now
        return self._record(now, begin, event)

    def finish(self):
        """Discard unconfirmed closure and release only minutes already elapsed."""
        if self._closed_at is None:
            return []
        self._armed = False
        self._last_open = self._closed_at = None
        return self._record(self.previous, None, False)['completed']
