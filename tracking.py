"""Frame-local tracking with bounded backward recovery. No facial features or identities."""
from collections import deque
from dataclasses import dataclass
import math
import numpy as np
from scipy.optimize import linear_sum_assignment


@dataclass
class Detection:
    t: int
    box: tuple
    score: float
    appearance: tuple = ()
    owner: int = 0

    def point(self):
        return [self.t, *self.box, round(self.score, 3)]


def center(box):
    x1, y1, x2, y2 = box
    return (x1 + x2) / 2, (y1 + y2) / 2


def height(box):
    return max(1, box[3] - box[1])


def appearance_distance(a, b):
    if not a or not b:
        return None
    return float(np.abs(np.asarray(a) - np.asarray(b)).sum() / 2)


def match_cost(anchor, candidate, predicted, backward=False):
    h = height(anchor.box)
    hh = height(candidate.box)
    if max(h/hh, hh/h) > 2.0:
        return math.inf
    x, y = center(candidate.box)
    dx, dy = abs(x - predicted[0])/h, abs(y - predicted[1])/h
    if dx > .9 or dy > .65:
        return math.inf
    appearance = appearance_distance(anchor.appearance, candidate.appearance)
    # Backward extensions must have actual appearance evidence.
    if backward and (appearance is None or appearance > .40):
        return math.inf
    if appearance is not None and appearance > .68:
        return math.inf
    return math.hypot(dx, dy) + .35*abs(math.log(hh/h)) + .85*(appearance or 0)


def predict(points, t, reverse=False):
    seq = points[:min(4, len(points))] if reverse else points[-min(4, len(points)):]
    first, last = seq[0], seq[-1]
    ref = first if reverse else last
    x, y = center(ref.box)
    if last.t == first.t:
        return x, y
    u, v = center(first.box)
    p, q = center(last.box)
    dt = (t-ref.t)/(last.t-first.t)
    return x+(p-u)*dt, y+(q-v)*dt


class Tracker:
    """Track only inside one scan; discard appearance descriptors on serialization."""
    def __init__(self, strong=.45, max_gap=900, back_ms=2500):
        self.strong = strong
        self.max_gap = max_gap
        self.back_ms = back_ms
        self.history = deque()
        self.tracks = {}
        self.refined = set()
        self.next_id = 1

    def step(self, t, detections):
        self.history.append((t, detections))
        while self.history and t-self.history[0][0] > self.back_ms + 1000:
            self.history.popleft()
        active = [(i, p) for i, p in self.tracks.items() if 0 < t-p[-1].t <= self.max_gap]
        # Global one-to-one assignment, with impossible and weak matches rejected.
        if active and detections:
            matrix = np.full((len(active), len(detections)), 1e5)
            for n, (i, points) in enumerate(active):
                pred = predict(points, t)
                for j, candidate in enumerate(detections):
                    cost = match_cost(points[-1], candidate, pred)
                    if candidate.score < self.strong and len(points) < 3:
                        continue
                    if cost <= 1.15:
                        matrix[n, j] = cost
            rs, cs = linear_sum_assignment(matrix)
            for n, j in zip(rs, cs):
                if matrix[n, j] >= 1e5:
                    continue
                i, points = active[n]
                detections[j].owner = i
                points.append(detections[j])
        for det in detections:
            if not det.owner and det.score >= self.strong:
                ident = self.next_id
                self.next_id += 1
                det.owner = ident
                self.tracks[ident] = [det]
        for ident, points in self.tracks.items():
            if len(points) >= 3 and ident not in self.refined:
                self._backtrack(ident, points)
                self.refined.add(ident)

    def _backtrack(self, ident, points):
        """Use earlier, unclaimed proposals and reverse motion to recover a prefix."""
        anchor = points[0]
        anchor_t = anchor.t
        # Estimate reverse motion from established early detections; do not
        # fit velocity repeatedly to increasingly uncertain recovered boxes.
        initial = list(points[:4])
        previous = anchor_t
        recovered = []
        for t, detections in reversed(self.history):
            if t >= anchor_t:
                continue
            if anchor_t-t > self.back_ms or previous-t > 450:
                break
            pred = predict(initial, t, reverse=True)
            scored = sorted((match_cost(anchor, d, pred, backward=True), j)
                            for j, d in enumerate(detections) if not d.owner)
            if not scored or scored[0][0] > .8:
                continue
            # Refuse ambiguous alternatives rather than invent a trajectory.
            if len(scored) > 1 and scored[1][0]-scored[0][0] < .15:
                continue
            d = detections[scored[0][1]]
            d.owner = ident
            recovered.append(d)
            previous = t
        points[:0] = reversed(recovered)

    def result(self):
        return {str(i): [d.point() for d in points] for i, points in self.tracks.items()
                if len(points) >= 3}
