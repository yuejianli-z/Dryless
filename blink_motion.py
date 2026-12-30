"""Time-based blink recognition, independent of the camera and UI."""
from collections import deque
import math


_REOPEN_MARGIN = .15
_CALIBRATION_SAMPLES = 8


class OpenEyeClock:
    """Credit only short, observed open-to-open intervals, never time spent blind."""

    MAX_SPAN = .25
    LOST = .75
    REST = .80

    def __init__(self):
        self.elapsed = 0.
        self.running = self.resting = self.restarted = False
        self._last = self._last_valid = self._closed_at = None

    def sample(self, now, valid, eye_open, blinked=False, reset=False):
        previous = self._last
        dt = 0. if previous is None else now - previous
        contiguous = previous is not None and 0 < dt <= self.MAX_SPAN
        lost = self._last_valid is not None and now - self._last_valid >= self.LOST
        self.restarted = reset or blinked or lost or dt < 0
        if self.restarted:
            self.elapsed = 0.
            self._last_valid = self._closed_at = None
        was_open = self.running
        self._last = now
        self.running = bool(valid and eye_open)
        self.resting = False
        if valid:
            self._last_valid = now
        if not valid or eye_open:
            self._closed_at = None
        else:
            if self._closed_at is None or dt > self.MAX_SPAN:
                self._closed_at = now
            if now - self._closed_at >= self.REST - 1e-9:
                self.resting = True
                self.restarted = self.restarted or self.elapsed > 0.
                self.elapsed = 0.
        if was_open and self.running and contiguous and not self.restarted:
            self.elapsed += dt


class BlinkMotion:
    """Compare each eye with its own open baseline, then confirm on reopening."""

    def __init__(self):
        self._history = (deque(maxlen=30), deque(maxlen=30))
        self._pose = []
        self.baselines = None
        self._last = None
        self._settings = None
        self._fast_since = None
        self.valid = self.calibrating = False
        self.ratio = None
        self.fast = False
        self._reset_closure()

    def _reset_closure(self):
        self._closed_at = None
        self._closed_frames = 0
        self._last_margin = self._entry = None
        self._enough_depth = False
        self._qualified = False
        self._recovery_since = None
        self.open = True

    def _learn(self, eyes):
        for history, value in zip(self._history, eyes):
            history.append(value)
        if len(self._history[0]) >= _CALIBRATION_SAMPLES:
            # Sorting two short buffers is cheaper than constructing two arrays.
            index = round((len(self._history[0]) - 1) * .8)
            self.baselines = tuple(sorted(h)[index] for h in self._history)

    def _learn_pose(self, eyes):
        """Replace both baselines together after a stable change of gaze."""
        if self._pose and any(abs(v - ref) > .12 * ref
                              for v, ref in zip(eyes, self._pose[0])):
            self._pose.clear()
        self._pose.append(eyes)
        if len(self._pose) == _CALIBRATION_SAMPLES:
            for h in self._history:
                h.clear()
            for pair in self._pose:
                self._learn(pair)
            self._pose.clear()
            return True
        return False

    def sample(self, now, eyes, threshold, min_ms, min_frames=0):
        """Confirm on reopening. A positive frame count replaces the time gate."""
        gap = 0 if self._last is None else now - self._last
        if min_frames:
            min_ms = 0
        settings = (threshold, min_ms, min_frames)
        if gap > .25 or gap < 0 or settings != self._settings:
            self._reset_closure()
            self._pose.clear()
            self._fast_since = None
        if gap > .75 or gap < 0:
            for h in self._history:
                h.clear()
            self.baselines = None
        self._settings = settings
        self.valid = self.calibrating = self.fast = False
        self.ratio = None
        if (not math.isfinite(now) or eyes is None or len(eyes) != 2
                or not all(math.isfinite(v) and 0 <= v <= .80 for v in eyes)):
            self._reset_closure()
            self._pose.clear()
            self._fast_since = None
            return False

        self._last = now
        if self.baselines is None:
            # Do not calibrate on closed eyelids or a zero denominator.
            if min(eyes) >= .055:
                self._learn(eyes)
            if self.baselines is None:
                self.calibrating = True
                return False

        self.valid = True
        low, high = sorted(v / b for v, b in zip(eyes, self.baselines))
        self.ratio = (low + high) / 2
        # A sideways gaze can shorten one eye's opening while enlarging
        # the other. Requiring both to stay above 80% freezes calibration
        # at center. Require stable opposing motion, never a lone sample
        # or a bilateral squint. A gaze change may span a blink, so check
        # before deciding if the eyes have reopened under the old pose.
        if (.55 <= low < .85 and 1.10 <= high < 1.90
                and self.ratio >= .88 and min(eyes) >= .055):
            if self._learn_pose(eyes):
                low, high = sorted(v / b for v, b in zip(eyes, self.baselines))
                self.ratio = (low + high) / 2
        elif self._pose:
            self._pose.clear()
        # A foreshortened eye can read slightly higher when looking sideways.
        # Require substantial movement of BOTH eyes. A wink must not qualify.
        margin = max(low - threshold, high - min(.90, threshold + .12))
        closed = margin < 0
        reopened = low >= min(.95, threshold + _REOPEN_MARGIN)
        # A different gaze may leave the eyes between the two thresholds.
        # Allow a sustained recovery even when one eye no longer reaches its
        # former full-open reading. Never teach the baseline a closed value.
        if not self.open and not closed and low >= threshold:
            if self._recovery_since is None:
                self._recovery_since = now
            reopened |= now - self._recovery_since >= .20
        else:
            self._recovery_since = None
        # For a manual dwell, interpolate the signed distance to *both*
        # closure conditions. Only use adjacent samples at 10 Hz or faster.
        # A slower stream can still qualify on observed time alone.
        interpolate = (min_ms > 0 and self._last_margin is not None
                       and 0 < gap <= .10 + 1e-9)
        if not interpolate:
            self._entry = None
        blink = False
        if closed:
            if self._closed_at is None:
                self._closed_at = now
                self._closed_frames = 1
                if interpolate:
                    lead = gap * (-margin) / (self._last_margin - margin)
                    self._entry = (lead, gap, self._last_margin)
            elif min_frames and gap > 0:
                self._closed_frames += 1
            elapsed = now - self._closed_at
            # A deep bilateral dip can last just one sampled frame. Weaker
            # asymmetric dips need more than one observation, even on Auto.
            self._enough_depth = self.ratio < threshold or elapsed >= .030
            # Count only actual, consecutive, valid closed samples. Never
            # interpolate missing frames or count the reopening as a frame.
            if (self._enough_depth and self._closed_frames >= min_frames
                    and elapsed + 1e-9 >= min_ms / 1000):
                self._qualified = True
            self.open = False
        elif not self._qualified and self._closed_at is not None:
            # Stop timing at the first exit from closure. Hysteresis and
            # sustained recovery only control when we report the event.
            if self._entry is not None and self._enough_depth:
                lead, entry_gap, entry_margin = self._entry
                # Require one visible transition. A jump straight from open
                # to closed and back gives no evidence about either edge.
                if min(entry_margin, margin) < _REOPEN_MARGIN:
                    tail = gap * (-self._last_margin) / (margin - self._last_margin)
                    # Credit at most one frame at the faster of the two edges.
                    extra = min(lead + tail, entry_gap, gap)
                    elapsed = (now - gap) - self._closed_at + extra
                    self._qualified = elapsed + 1e-9 >= min_ms / 1000
            self._closed_at = None

        if reopened:
            blink = self._qualified
            self._reset_closure()
            if low >= .8 and not self._pose:
                self._learn(eyes)
        self._last_margin = margin

        # Spend extra detections only around transitions. During a sustained
        # squint/closure, inexpensive ROI checks still catch the reopening.
        if not self.open or (low < .78 and high < .94):
            if self._fast_since is None or (closed and self._closed_at == now):
                self._fast_since = now
            self.fast = now - self._fast_since < .35
        else:
            self._fast_since = None
        return blink
