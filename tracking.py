"""Bounded same-video track association and backward proposal recovery."""
from collections import deque
from dataclasses import dataclass
import math
import statistics
import numpy as np
from scipy.optimize import linear_sum_assignment


@dataclass
class Detection:
    t: int
    box: tuple
    score: float
    appearance: tuple = ()
    owner: int = 0
    recovered: bool = False

    def point(self):
        return [self.t, *self.box, round(self.score, 3)]


def center(box):
    x1, y1, x2, y2 = box
    return (x1 + x2) / 2, (y1 + y2) / 2


def height(box):
    return max(1, box[3] - box[1])


def appearance_distance(a, b):
    if not a or not b or len(a) != len(b):
        return None
    return float(np.abs(np.asarray(a) - np.asarray(b)).sum() / 2)


def match_cost(anchor, candidate, predicted, backward=False, gallery=()):
    """Normalized motion, scale and appearance; reject incompatible proposals."""
    h, hh = height(anchor.box), height(candidate.box)
    if max(h/hh, hh/h) > 2.0:
        return math.inf
    x, y = center(candidate.box)
    dx, dy = abs(x - predicted[0])/h, abs(y - predicted[1])/h
    if dx > .9 or dy > .65:
        return math.inf
    distances = [appearance_distance(a, candidate.appearance)
                 for a in (anchor.appearance, *gallery)]
    valid = [d for d in distances if d is not None]
    # Median of the three closest recent observations (not a single accidental match).
    appearance = statistics.median(sorted(valid)[:3]) if valid else None
    if backward and (appearance is None or appearance > .40):
        return math.inf
    if appearance is not None and appearance > .68:
        return math.inf
    return math.hypot(dx, dy) + .35*abs(math.log(hh/h)) + .85*(appearance or 0)


def predict(points, t, reverse=False):
    """Robust short-window median velocity, rather than a single noisy endpoint."""
    seq = points[:min(5, len(points))] if reverse else points[-min(5, len(points)):]
    ref = seq[0] if reverse else seq[-1]
    x, y = center(ref.box)
    velocities = []
    for a,b in zip(seq,seq[1:]):
        if b.t <= a.t:
            continue
        u,v = center(a.box)
        p,q = center(b.box)
        velocities.append(((p-u)/(b.t-a.t),(q-v)/(b.t-a.t)))
    if not velocities:
        return x,y
    vx = statistics.median(p[0] for p in velocities)
    vy = statistics.median(p[1] for p in velocities)
    return x+vx*(t-ref.t),y+vy*(t-ref.t)


def assignment(costs, limit=1.15):
    """Global one-to-one matching with an explicit unmatched alternative per track."""
    if not costs.size:
        return []
    nr,nc = costs.shape
    # Infeasible matches are more expensive than leaving a candidate unmatched.
    matrix = np.full((nr,nc+nr),1e5)
    matrix[:,:nc] = np.where(np.isfinite(costs)&(costs < limit),costs,1e5)
    for i in range(nr):
        matrix[i,nc+i] = limit
    rs,cs = linear_sum_assignment(matrix)
    return [(int(i),int(j)) for i,j in zip(rs,cs) if j<nc and matrix[i,j]<limit]


class Tracker:
    """Track only within a single scan; appearance is never serialized."""
    def __init__(self, strong=.45, max_gap=900, back_ms=2500):
        self.strong = strong
        self.max_gap = max_gap
        self.back_ms = back_ms
        self.history = deque()
        self.tracks = {}
        self.active = set()
        self.refined = set()
        self.gallery = {}
        self.confirmed = set()
        self.next_id = 1
        self.last_t = -1

    def _remember(self, ident, detection):
        if detection.score >= self.strong and detection.appearance:
            self.gallery[ident].append(detection.appearance)

    def _retire(self, ident):
        self.active.discard(ident)
        self.gallery.pop(ident,None)
        points = self.tracks[ident]
        if ident in self.confirmed:
            # Release coarse color descriptors; preserve geometry and provenance.
            for d in points:
                d.appearance = ()
        else:
            # Recent proposals remain in the bounded buffer for recovery.
            for d in points:
                d.owner = 0
            self.tracks.pop(ident,None)

    def step(self, t, detections):
        if t <= self.last_t:
            raise ValueError("Frame times must be strictly increasing")
        self.last_t = t
        self.history.append((t, detections))
        while self.history and t-self.history[0][0] > self.back_ms + 1000:
            self.history.popleft()
        for ident in list(self.active):
            if t-self.tracks[ident][-1].t > self.max_gap:
                self._retire(ident)
        active = [(i,self.tracks[i]) for i in sorted(self.active)]
        matched = set()
        if active and detections:
            matrix = np.full((len(active),len(detections)),math.inf)
            for n,(i,points) in enumerate(active):
                pred = predict(points,t)
                for j,candidate in enumerate(detections):
                    if candidate.score < self.strong and i not in self.confirmed:
                        continue
                    cost = match_cost(points[-1],candidate,pred,gallery=tuple(self.gallery[i]))
                    if not math.isfinite(cost):
                        continue
                    # Weak proposals cannot establish a track and face stricter gating.
                    gate = .75 if candidate.score < self.strong else 1.15
                    if cost < gate:
                        matrix[n,j] = cost
            for n,j in assignment(matrix):
                i,points = active[n]
                d = detections[j]
                d.owner = i
                points.append(d)
                matched.add(i)
                self._remember(i,d)
        for det in detections:
            if not det.owner and det.score >= self.strong:
                ident = self.next_id
                self.next_id += 1
                det.owner = ident
                self.tracks[ident] = [det]
                self.gallery[ident] = deque(maxlen=6)
                self._remember(ident,det)
                self.active.add(ident)
                matched.add(ident)
        # Only evaluate tracks that actually received a proposal this frame.
        newly_confirmed = []
        for ident in sorted(matched):
            points = self.tracks[ident]
            if len(points) >= 3 and ident not in self.confirmed:
                self.confirmed.add(ident)
                newly_confirmed.append(ident)
        # Recover prefixes jointly so two expanding tracks cannot claim the same box.
        self._backtrack_many(newly_confirmed)
        for ident in newly_confirmed:
            self.refined.add(ident)

    def _backtrack_many(self, identities):
        if not identities:
            return
        initials = {i:list(self.tracks[i][:4]) for i in identities}
        prev = {i:p[0].t for i,p in initials.items()}
        recovered = {i:[] for i in identities}
        candidates = set(identities)
        for t, detections in reversed(self.history):
            eligible = []
            for i in sorted(candidates):
                anchor = initials[i][0]
                if t >= anchor.t:
                    continue
                if anchor.t-t > self.back_ms or prev[i]-t > 450:
                    candidates.discard(i)
                    continue
                eligible.append(i)
            if not candidates:
                break
            free = [d for d in detections if not d.owner]
            if not eligible or not free:
                continue
            matrix = np.full((len(eligible),len(free)),math.inf)
            for n,i in enumerate(eligible):
                initial = initials[i]
                gallery = tuple(p.appearance for p in initial if p.appearance)
                for j,d in enumerate(free):
                    cost=match_cost(initial[0],d,predict(initial,t,reverse=True),True,gallery)
                    if cost < .8:
                        matrix[n,j] = cost
                # A nearly equivalent second choice is ambiguous: skip this frame.
                finite=sorted(v for v in matrix[n] if math.isfinite(v))
                if len(finite)>1 and finite[1]-finite[0] < .15:
                    matrix[n,:]=math.inf
            # Also reject a proposal nearly equally compatible with two new tracks.
            for j in range(len(free)):
                finite = sorted(v for v in matrix[:,j] if math.isfinite(v))
                if len(finite)>1 and finite[1]-finite[0] < .15:
                    matrix[:,j] = math.inf
            for n,j in assignment(matrix,.8):
                i = eligible[n]
                d = free[j]
                d.owner = i
                d.recovered = True
                recovered[i].append(d)
                prev[i] = t
        for i,points in recovered.items():
            self.tracks[i][:0] = reversed(points)

    def result(self):
        return {str(i):[d.point() for d in points] for i,points in self.tracks.items()
                if i in self.confirmed}

    def quality(self, ident):
        points = self.tracks[int(ident)]
        gaps = [b.t-a.t for a,b in zip(points,points[1:])]
        strong = [d.t for d in points if d.score>=self.strong and not d.recovered]
        return dict(first_strong_ms=strong[0] if strong else points[0].t,
                    recovered_points=sum(d.recovered for d in points),
                    max_gap_ms=max(gaps,default=0),
                    points=len(points))
