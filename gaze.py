"""Coarse pose and lateral gaze from the same mesh as blink recognition."""
import math

from blink_motion import OpenEyeClock


_FACE = (1, 234, 454, 10, 152)
_NOSE, _CHEEK_A, _CHEEK_B, _FOREHEAD, _CHIN = _FACE
_RIGHT_IRIS, _LEFT_IRIS = 468, 473
GAZE_INDICES = (*_FACE, _RIGHT_IRIS, _LEFT_IRIS)


def pixel_point(p, width, height, margin=0.):
    if p is None or not (-margin <= p.x <= 1 + margin and -margin <= p.y <= 1 + margin):
        return None
    for score in (getattr(p, "presence", None), getattr(p, "visibility", None)):
        if score is not None and not score >= .5:
            return None
    return p.x * width, p.y * height


def _offset(point, start, end):
    """Signed position relative to the midpoint in units of the axis length."""
    dx, dy = end[0] - start[0], end[1] - start[1]
    return ((point[0] - start[0]) * dx + (point[1] - start[1]) * dy) / (dx*dx + dy*dy) - .5


def _axis(nose, a, b, width, height):
    # A close-up can have the hairline or chin just beyond the frame while
    # both eyes remain visible. Only allow that margin for the face contour.
    start, end = pixel_point(a, width, height, .25), pixel_point(b, width, height, .25)
    if not start or not end:
        return None
    span = math.dist(start, end)
    if span < 16:
        return None
    # MediaPipe's z coordinates use the image width as their scale.
    za, zb = getattr(a, "z", None), getattr(b, "z", None)
    slope = (zb - za) * width / span if za is not None and zb is not None else 0.
    return _offset(nose, start, end), slope


def head_offset(marks, left, right, width, height):
    """Return lateral nose offset, or None if pose precludes a reliable view.

    This check must also work on shut eyes. It uses neither iris locations
    nor the distance between the lids.
    """
    if min(left[1], right[1]) < .60 * max(left[1], right[1]):
        return None
    for _, span, points in (left, right):
        if any(min(x, y, width - x, height - y) < .08 * span for x, y in points):
            return None
    if not any(i < len(marks) and marks[i] is not None for i in _FACE):
        return 0.  # Eye-only input has no pose information.
    if len(marks) <= _CHEEK_B:
        return None
    nose = pixel_point(marks[_NOSE], width, height)
    if not nose:
        return None
    across = _axis(nose, marks[_CHEEK_A], marks[_CHEEK_B], width, height)
    down = _axis(nose, marks[_FOREHEAD], marks[_CHIN], width, height)
    if not across or not down:
        return None
    # A high-mounted camera can place the nose far below the face midpoint
    # even when both eyes are in plain view. Reject only extreme foreshortening.
    if (abs(across[0]) < .40 and abs(across[1]) < .65
            and -.22 < down[0] < .32 and -1.25 < down[1] < 1.25):
        return across[0]
    return None


def _iris_offset(marks, index, eye, width, height):
    center = pixel_point(marks[index], width, height) if index < len(marks) else None
    if not center:
        return None
    _, span, points = eye
    a, b = points[0], points[3]
    x, y = center[0] - a[0], center[1] - a[1]
    if abs((b[0] - a[0]) * y - (b[1] - a[1]) * x) > .25 * span * span:
        return None
    offset = _offset(center, a, b)
    return offset if abs(offset) <= .38 else None


class SideView:
    """Display-only indication. Require a consistent direction across samples."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.active = False
        self._last = self._since = self._direction = None

    def sample(self, now, yaw, marks, left, right, width, height):
        if self._last is not None and not 0 < now - self._last <= OpenEyeClock.MAX_SPAN:
            self.reset()
        self._last = now
        # A lower release threshold keeps jitter at the boundary from
        # alternating the label. A lone outlier never starts an indication.
        threshold = .67 if self.active else 1.
        signal = yaw / .18
        # A clear head turn remains lateral even when eyes counter-rotate.
        # Otherwise average the two iris offsets to cancel inward bias.
        if abs(signal) < threshold:
            a = _iris_offset(marks, _LEFT_IRIS, left, width, height)
            b = _iris_offset(marks, _RIGHT_IRIS, right, width, height)
            if a is not None and b is not None and a * b > 0 and abs(a - b) <= .16:
                signal = (a + b) / 2 / .105
        direction = signal > 0
        if abs(signal) < threshold:
            self.reset()
        elif not self.active and direction != self._direction:
            self._direction, self._since = direction, now
        elif now - self._since >= .08:
            self.active = True
