"""Time-based blink recognition, independent of the camera and UI."""
from collections import deque
from enum import Enum
import math


_REOPEN_MARGIN = .15
_CALIBRATION_SAMPLES = 8


class EyeState(str, Enum):
    """One decision per observation. A blink is an event on return to OPEN."""

    ABSENT = "absent"
    CALIBRATING = "calibrating"
    UNKNOWN = "unknown"
    OPEN = "open"
    CLOSED = "closed"
    OPENING = "opening"
    RESTING = "resting"


class MonitorStatus:
    """Filter short tracking interruptions for display only, never for alerts."""

    def __init__(self):
        self.shown = None
        self._last_seen = None
        self._pending = self._since = None

    def sample(self, now, state):
        if state in (EyeState.OPEN, EyeState.CLOSED, EyeState.OPENING, EyeState.RESTING):
            self._last_seen = now
            self._pending = None
            if state == EyeState.OPEN or state == EyeState.RESTING:
                self.shown = state
            elif self.shown != EyeState.RESTING:
                self.shown = EyeState.CLOSED
        elif self.shown is None:
            self.shown = state
        elif self._last_seen is not None:
            # Short gaps during a blink must not blank the gauges or show an
            # error. Alternating uncertain states share one timeout.
            if now - self._last_seen >= OpenEyeClock.LOST:
                self.shown, self._last_seen = state, None
                self._pending = None
        elif self._pending != state:
            self._pending, self._since = state, now
        elif now - self._since >= OpenEyeClock.MAX_SPAN:
            self.shown = state
        return self.shown


class OpenEyeClock:
    """Credit only short, observed open-to-open intervals, never time spent blind."""

    MAX_SPAN = .25
    LOST = .75
    REST = .80
    # One incomplete period of loss followed by one of closure.
    MAX_IDLE = LOST + REST

    def __init__(self):
        self.elapsed = 0.
        self.running = self.restarted = False
        self._last = self._last_valid = self._last_open = None
        self._state = EyeState.ABSENT
        self._closed_at = None

    def sample(self, now, state, blinked=False, reset=False):
        if state == EyeState.OPENING:
            state = EyeState.CLOSED  # timer remains paused until fully open
        dt = 0. if self._last is None else now - self._last
        contiguous = 0 < dt <= self.MAX_SPAN
        lost = self._last_valid is not None and now - self._last_valid >= self.LOST
        # If the reopening was hidden, discard the old countdown. This is
        # deliberately independent of whether a blink can be counted.
        observed = state in (EyeState.OPEN, EyeState.CLOSED)
        interrupted = self._state == EyeState.CLOSED and (not observed or dt > self.MAX_SPAN)
        # Clear the countdown at the end of a possible short blink. The
        # stronger confirmation used for the UI can arrive much later.
        ended_rest = (self._closed_at is not None and (state == EyeState.OPEN or self.elapsed > 0)
                      and now - self._closed_at >= self.REST - 1e-9)
        if state != EyeState.CLOSED:
            self._closed_at = None
        elif self._closed_at is None or dt > self.MAX_SPAN:
            self._closed_at = now
        stale = (self.elapsed > 0 and self._last_open is not None
                 and now - self._last_open >= self.MAX_IDLE)
        self.restarted = (reset or blinked or lost or stale or interrupted or ended_rest or dt < 0
                          or (state == EyeState.RESTING and self._state != state))
        if self.restarted:
            self.elapsed = 0.
            self._last_valid = self._last_open = None
        was_open = self.running
        self._state, self._last = state, now
        self.running = state == EyeState.OPEN
        if self.running:
            self._last_open = now
        if observed:
            self._last_valid = now
        if was_open and self.running and contiguous and not self.restarted:
            self.elapsed += dt


class BlinkMotion:
    """Compare each eye with its own open baseline, then confirm on reopening."""

    # The adjustable blink gate is intentionally separate from the stronger
    # evidence needed to tell the user that both eyes have stayed closed.
    SUSTAINED_SECONDS = 2.0

    def __init__(self):
        self._history = (deque(maxlen=30), deque(maxlen=30))
        self._pose = []
        self.baselines = None
        self._prior_open = None
        self._dip = None
        self.state = EyeState.CALIBRATING
        self._armed = False
        self._seen_open = False
        self._shut_since = None
        self._deep_since = None
        self._uncertain_since = None
        self._startup = deque(maxlen=_CALIBRATION_SAMPLES)
        self._confirmed_open = deque(maxlen=_CALIBRATION_SAMPLES)
        self._last_blink = None
        self._narrow_ref = self._narrow_dip = None
        self._narrow_confirmed = False
        self._last = None
        self._settings = None
        self._fast_since = None
        self.valid = self.calibrating = False
        self.ratio = None
        self.fast = False
        self._reset_closure()

    def _reset_closure(self):
        self._closed_at = None
        self._lowest = None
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

    def _clear_startup(self):
        self._startup.clear()
        self._confirmed_open.clear()
        self._narrow_ref = self._narrow_dip = None
        self._narrow_confirmed = False

    def _calibrate(self, now, eyes, scores=None):
        """A static narrow opening alone cannot establish an awake baseline."""
        # With an elevated camera an open eye can subtend only a few pixels.
        # Train each side separately after independent visual confirmation.
        if (scores is not None and min(scores) >= .85 and min(eyes) >= .025
                and not (self._prior_open and all(v < .60 * b for v, b in zip(eyes, self._prior_open)))):
            self._confirmed_open.append(eyes)
            if len(self._confirmed_open) == _CALIBRATION_SAMPLES:
                for pair in self._confirmed_open:
                    self._learn(pair)
                self._clear_startup()
                return True
        else:
            self._confirmed_open.clear()
        # For naturally narrow eyes require a stable level, a bilateral dip,
        # then a return to that level. The calibration motion never counts.
        if self._narrow_ref is not None:
            ref = self._narrow_ref
            if now - self._narrow_dip >= OpenEyeClock.REST:
                self._clear_startup()
            elif self._narrow_confirmed and all(.80 * b <= v <= 1.20 * b for v, b in zip(eyes, ref)):
                self._startup.append(eyes)
                if len(self._startup) >= 2:
                    for _ in range(_CALIBRATION_SAMPLES):
                        self._learn(ref)
                    self._clear_startup()
                    return True
                return False
            elif all(v < .65 * b for v, b in zip(eyes, ref)):
                self._narrow_confirmed = True
                self._startup.clear()
                return False
            else:
                self._clear_startup()

        if len(self._startup) == _CALIBRATION_SAMPLES:
            ref = self._startup[0]
            if all(v < .50 * b for v, b in zip(eyes, ref)):
                self._narrow_ref, self._narrow_dip = ref, now
                self._startup.clear()
                return False
        # A reliably closed sample can confirm a dip, never an open baseline.
        if scores is not None and max(scores) <= .1:
            self._startup.clear()
            return False
        if min(eyes) < (.025 if scores is not None else .055):
            self._startup.clear()
            return False
        if self._startup and any(abs(v - b) > .25 * b for v, b in zip(eyes, self._startup[0])):
            self._startup.clear()
        self._startup.append(eyes)
        if len(self._startup) < _CALIBRATION_SAMPLES:
            return False
        # These image-space ratios are conservative startup heuristics.
        # A single high outlier must not unlock a sustained low reading.
        if self._prior_open and all(v < .60 * b for v, b in zip(eyes, self._prior_open)):
            return False
        if not all(min(pair) >= .10 and max(pair) >= .15 for pair in self._startup):
            return False
        for pair in self._startup:
            self._learn(pair)
        self._clear_startup()
        return True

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

    def _check_recent_dip(self, now, eyes, low, high, threshold):
        """Auto only. Check a dip against the opening AFTER a quick turn."""
        if self._dip and (now - self._dip[0] > .25 or low >= .85):
            self._dip = None
        if low < threshold and high < .80:
            if self._dip is None or self.ratio < self._dip[1]:
                self._dip = (now, self.ratio, eyes)
        # Require two matching, reopened samples of the new gaze. A lone
        # pose outlier must never change the ordinary closure/reopen gates.
        if self._dip is None or len(self._pose) < 2 or now <= self._dip[0]:
            return False
        # Average the two stable observations. Picking the smaller of each
        # pair biases both ratios upward when landmarks jitter. Keep the
        # bilateral cap even when one eye clearly crosses the threshold.
        lo, hi = sorted(2 * v / (a + b) for v, a, b in
                        zip(self._dip[2], self._pose[-2], self._pose[-1]))
        deep = (lo + hi) / 2 < threshold or lo < .85 * threshold
        return hi < min(.90, threshold + .12) and deep

    def sample(self, now, eyes, threshold, min_ms, min_frames=0, *,
               face_present=True, reliable_view=True, scores=None):
        """Confirm on reopening. A positive frame count replaces the time gate."""
        gap = 0 if self._last is None else now - self._last
        if min_frames:
            min_ms = 0
        settings = (threshold, min_ms, min_frames)
        if gap > OpenEyeClock.MAX_SPAN or gap < 0 or settings != self._settings:
            self._last_blink = None
            self._reset_closure()
            self._deep_since = None
            self._pose.clear()
            self._clear_startup()
            self._armed = False
            self._seen_open = False
            self._shut_since = None
            self._uncertain_since = None
            self._dip = None
            self._fast_since = None
        if gap == 0 and self._last is not None:
            self._dip = None
            self._clear_startup()
        if gap >= OpenEyeClock.LOST or gap < 0:
            if self.baselines is not None:
                self._prior_open = self.baselines
            if gap < 0 or gap >= 30:
                self._prior_open = None
            for h in self._history:
                h.clear()
            self.baselines = None
        self._settings = settings
        self.valid = self.calibrating = self.fast = False
        self.ratio = None
        if (not face_present or not reliable_view or not math.isfinite(now) or eyes is None or len(eyes) != 2
                or not all(math.isfinite(v) and 0 <= v <= .80 for v in eyes)):
            self._reset_closure()
            self._deep_since = None
            self._pose.clear()
            self._clear_startup()
            self.state = EyeState.UNKNOWN if face_present else EyeState.ABSENT
            self._armed = False
            self._seen_open = False
            self._shut_since = None
            self._uncertain_since = None
            self._dip = None
            self._fast_since = None
            return False

        self._last = now
        if self.baselines is None:
            if not self._calibrate(now, eyes, scores):
                self.state = EyeState.CALIBRATING
                self.calibrating = True
                return False
            self._prior_open = None

        self.valid = True
        low, high = sorted(v / b for v, b in zip(eyes, self.baselines))
        self.ratio = (low + high) / 2
        # A sideways gaze can shorten one eye's opening while enlarging
        # the other. Requiring both to stay above 80% freezes calibration
        # at center. Require stable opposing motion, never a lone sample
        # or a bilateral squint. A gaze change may span a blink, so check
        # before deciding if the eyes have reopened under the old pose.
        if (.45 <= low < .85 and 1.10 <= high < 1.90
                and (scores is None or max(scores) > .35)
                and self.ratio >= .80 and min(eyes) >= .055):
            if self._learn_pose(eyes):
                low, high = sorted(v / b for v, b in zip(eyes, self.baselines))
                self.ratio = (low + high) / 2
        elif self._pose:
            self._pose.clear()
        # At a strict threshold the far eye can miss the old gate during a
        # turn. Compare with the new gaze, never relax a manual dwell or infer
        # a reopening against a bilateral closed classification.
        recovered_dip = (gap > 0 and not min_frames and not min_ms and
                         (scores is None or threshold <= .50) and
                         self._check_recent_dip(now, eyes, low, high, threshold) and
                         (scores is None or max(scores) > .35))
        # A foreshortened eye can read slightly higher when looking sideways.
        # Require substantial movement of BOTH eyes. A wink must not qualify.
        margin = max(low - threshold, high - min(.90, threshold + .12))
        if low < .45 and high >= .72:
            # Even a permissive user threshold cannot turn a wink or an
            # obscured eye into evidence that BOTH eyes have closed.
            margin = max(0., margin)
        closed = margin < 0
        reopened = low >= min(.95, threshold + _REOPEN_MARGIN) or len(self._pose) >= 2
        both_shut = False
        if scores is not None:
            # Mesh motion survives noisy eye crops. The local classifier can
            # confirm less pronounced motion and release the timer promptly
            # while the video mesh is still smoothing the reopening.
            both_shut = max(scores) <= .35
            both_open = min(scores) >= .70
            geometry = high < .67 and self.ratio < .55
            closed = closed and (geometry or (both_shut and self.ratio < .68))
            reopened = low >= min(.73, threshold + _REOPEN_MARGIN) or len(self._pose) >= 2
            # With video smoothing, the eyelids can rise well before their
            # landmarks return to baseline. Require independent open scores
            # and an actual rise on BOTH sides of a confirmed, brief dip.
            rising = (self._qualified and self._armed and self._lowest is not None
                      and min(scores) >= .85 and low >= .28 and self.ratio >= .36
                      and all(v - a >= .15 * b for v, a, b in
                              zip(eyes, self._lowest, self.baselines)))
            if rising or (both_open and low >= .44 and self.ratio >= .55):
                closed, reopened = False, True
            elif closed or both_shut:
                reopened = False
            if not closed:
                margin = max(0., margin)
        # A different gaze may leave the eyes between the two thresholds.
        # Allow a sustained recovery even when one eye no longer reaches its
        # former full-open reading. Never teach the baseline a closed value.
        if not self.open and not closed and low >= threshold and not both_shut:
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
            if scores is not None and (self._lowest is None or sum(eyes) < sum(self._lowest)):
                self._lowest = eyes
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
            self._lowest = None

        if reopened or recovered_dip:
            blink = self._qualified or recovered_dip
            if blink:
                self._dip = None
            self._reset_closure()
            if (low >= .8 or (not blink and scores is not None and min(scores) >= .85
                              and low >= .50 and self.ratio >= .62)) and not self._pose:
                self._learn(eyes)
        # A failure to meet the blink gate does not prove the eyes are open.
        # In particular a very asymmetric reading is not evidence of rest.
        ambiguous = low < .45 or (low < threshold and self.ratio < .60)
        if scores is not None:
            ambiguous = not reopened and (ambiguous or both_shut)
        if closed:
            state = EyeState.CLOSED
        elif (not self.open and low >= threshold and not ambiguous
              and self._recovery_since is not None):
            # Visible lids moving through the reopening band are tracked.
            # Don't call this missing data or count a blink until confirmed.
            state = EyeState.OPENING
        elif ambiguous or not self.open:
            state = EyeState.UNKNOWN
        else:
            state = EyeState.OPEN
        # End a possible blink at 800 ms. Showing a sustained closure needs
        # continuous, much stronger bilateral evidence after a known open.
        too_long = (self._shut_since is not None
                    and now - self._shut_since >= OpenEyeClock.REST - 1e-9)
        deep = closed and high <= .55 and self.ratio <= .48 and max(eyes) <= .14
        if scores is not None:
            deep = deep and both_shut
        if not deep:
            self._deep_since = None
        elif self._deep_since is None and self._seen_open:
            self._deep_since = now
        if state == EyeState.CLOSED:
            if self._shut_since is None:
                self._shut_since = now
            elif (self._deep_since is not None
                  and now - self._deep_since >= self.SUSTAINED_SECONDS - 1e-9):
                state = EyeState.RESTING
            elif too_long and self._deep_since is None:
                state = EyeState.UNKNOWN
        elif state != EyeState.OPENING:
            self._shut_since = None
        if state != EyeState.UNKNOWN:
            self._uncertain_since = None
        elif self._uncertain_since is None:
            self._uncertain_since = now
        elif now - self._uncertain_since >= OpenEyeClock.MAX_SPAN:
            # Do not keep a pending blink armed through an extended occlusion.
            self._armed = self._qualified = False
            self._dip = None
        if too_long:
            self._armed = False
            self._dip = None
        blink = blink and self._armed and state == EyeState.OPEN
        if blink and scores is not None:
            # One reopening can cross the threshold more than once.
            blink = self._last_blink is None or now - self._last_blink >= .15
            if blink:
                self._last_blink = now
        if state == EyeState.OPEN:
            self._armed = True
            self._seen_open = True
        self.state = state
        self._last_margin = margin

        # Spend extra detections only around transitions. During a sustained
        # squint/closure, inexpensive ROI checks still catch the reopening.
        if not self.open or self._dip is not None or (low < .78 and high < .94):
            if self._fast_since is None or (closed and self._closed_at == now):
                self._fast_since = now
            self.fast = now - self._fast_since < .35
        else:
            self._fast_since = None
        return blink
