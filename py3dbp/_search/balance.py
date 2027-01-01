"""Moves the load of a container so that its weight is where the limits want it.

The search looks for loads that are pushed against a corner, and a limit is only true
or false for a complete load. So the search does not see the limits while it fills a
container. When it is full, settle() looks for another way to put the same boxes:

1. It cuts the load where no box crosses the cut. The parts can then change places, and
   each one can be seen in a mirror, and everything is as good as before.
2. It moves the parts together along the free room, without rounding: the units of the
   search are too large for that.
3. It exchanges boxes with the same size and another weight.

With gaps, a cut is only where there is enough room between both sides, and each part
knows how much it needs before and after it.

It does not try everything. When it finds nothing, that is not a proof of anything.

All the centers here are doubled, so that they are whole numbers.
"""

from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, replace
from fractions import Fraction
from math import ceil, floor, inf
from typing import NamedTuple

from .._spaces import Space
from ..models import Door
from .problem import Container, Placed, Problem, get_distance
from .rules import follows_rules, get_shared_base

MOST_TRIES = 3_000  # exchanges of parts or boxes, for each axis
MOST_ROUNDS = 3  # over both axes
FEW_PARTS = 12  # with more parts in a line, only neighbours change places
FINEST = 6  # decimals of a unit
ALMOST = 1e-9  # the search uses floats, and the answer is then checked exactly

Spend = Callable[[float], None]


class _Row(NamedTuple):
    """A limit at one moment of the route: slope * (moment + t * reach) + rest <= 0.

    t goes from 0, with all pushed to the start of the axis, to 1, with all at the end.
    """

    moment: int  # which moment of the route
    slope: int
    constant: int
    rest: int  # with the weight of all the boxes already in
    scale: float


@dataclass(slots=True)
class _Part:
    """Boxes that move together. The moments are from the start of the part."""

    members: list[int]
    start: Fraction  # where it is now
    length: Fraction
    weights: list[int]  # one for each moment of the route
    moments: list[Fraction]
    lowest_stop: int
    highest_stop: int
    before: int = 0  # the room that its gaps need before it, and after it
    after: int = 0
    is_mirrored: bool = False


@dataclass(slots=True)
class _Line:
    """Parts one after another, and the room that they have to move."""

    parts: list[_Part]
    start: Fraction
    free: Fraction
    can_mirror: bool
    direction: int  # 1 if the door is at the end of the axis, -1 at the start, or 0

    def find_starts(self) -> list[Fraction]:
        """Return where each part starts, when all are pushed to the start.

        The last number is where the line ends, with the room that it needs there.
        """
        starts = []
        end, after = self.start, 0
        for part in self.parts:
            if after or part.before:
                end += max(after, part.before)
            starts.append(end)
            end += part.length
            after = part.after
        return [*starts, end + after]


def settle(
    problem: Problem, container: Container, placed: Sequence[Placed], spend: Spend
) -> tuple[Placed, ...] | None:
    """Return the same boxes in places that follow the limits, or None if unknown."""
    return _settle(problem, container, placed, spend)[0]


def _settle(
    problem: Problem, container: Container, placed: Sequence[Placed], spend: Spend
) -> tuple[tuple[Placed, ...] | None, "_Side | None"]:
    """Return also the side that could not follow its limits."""
    now = tuple(placed)
    spend(5 + len(now))
    if follows_limits(problem, container, now):
        return now, None
    if any(limit.every_stop and limit.most < 0 for limit in container.limits):
        if any(problem.boxes[p.box].stop for p in now):
            return None, None  # what is fixed is wrong when the rest is out
    for _ in range(MOST_ROUNDS):
        for axis in sorted({limit.axis for limit in container.limits}):
            side = _Side(problem, container, now, axis, spend)
            moved = side.solve()
            if moved is None:
                return None, side
            now = moved
        # To exchange boxes for one axis can spoil the other one.
        if follows_limits(problem, container, now):
            break
    else:
        return None, None
    if problem.has_physics and _find_obstacles(container):
        # Something can be on a fixed box, or under one.
        spend((len(now) + len(container.fixed)) ** 2)
        if not follows_rules(problem, now, container):
            return None, None
    return now, None


def follows_limits(
    problem: Problem, container: Container, placed: Sequence[Placed]
) -> bool:
    """Tell if the limits accept some boxes, when they leave and after each stop."""
    boxes = problem.boxes
    for after in _get_moments(problem, container, placed):
        left = [p for p in placed if after < 0 or boxes[p.box].stop > after]
        weight = sum(boxes[p.box].weight for p in left)
        moments = {
            axis: sum(boxes[p.box].weight * _get_center(p, axis) for p in left)
            for axis in (0, 2)
        }
        for limit in container.limits:
            if after >= 0 and not limit.every_stop:
                continue
            if limit.slope * moments[limit.axis] + limit.constant * weight > limit.most:
                return False
    return True


def choose_out(
    problem: Problem, container: Container, placed: Sequence[Placed], spend: Spend
) -> tuple[tuple[Placed, ...] | None, list[int]]:
    """Return what settle() does, and if it finds nothing, which boxes to take out."""
    moved, side = _settle(problem, container, placed, spend)
    if moved is not None:
        return moved, []
    if side is None:
        heaviest = max(
            range(len(placed)), key=lambda n: (problem.boxes[placed[n].box].weight, n)
        )
        return None, [heaviest]
    return None, side.choose_out()


def _get_moments(
    problem: Problem, container: Container, placed: Sequence[Placed]
) -> list[int]:
    """Return the moments of the route that count: -1 to leave, or after a stop."""
    if not any(limit.every_stop for limit in container.limits):
        return [-1]
    stops = {problem.boxes[p.box].stop for p in placed} - {0}
    return [-1, *sorted(stops)]


def _get_center(placed: Placed, axis: int) -> int:
    """Return its center along an axis, multiplied by two."""
    return 2 * placed[1 + axis] + placed[4 + axis]


def _find_obstacles(container: Container) -> list[tuple[Space, int | None]]:
    """Return what is in the way of a box that moves without going up or down.

    Each one comes with the gap that it asks for.
    """
    width, _, depth = container.size
    return [
        (region, gap)
        for region, gap in zip(container.taken, container.gaps, strict=True)
        if (region[0], region[2], region[3], region[5]) != (0, 0, width, depth)
    ]


class _Side:
    """The load of a container along one axis."""

    def __init__(
        self,
        problem: Problem,
        container: Container,
        placed: tuple[Placed, ...],
        axis: int,
        spend: Spend,
    ) -> None:
        self._problem = problem
        self._container = container
        self._axis = axis
        self._other = 2 - axis
        self._spend = spend
        self._placed = placed
        self._moments = _get_moments(problem, container, placed)
        self._tries = 0
        self._obstacles = _find_obstacles(container)
        # The room behind the last whole unit counts, if nothing can be in the way.
        self._gaps = [problem.boxes[p.box].gap for p in placed]
        self._has_gaps = any(self._gaps)
        self._end = (
            Fraction(container.size[axis])
            if container.taken
            else container.room[axis // 2]
        )
        self._measure()

    def _measure(self) -> None:
        """Cut the load again, and measure all of it."""
        self._spend(3 * len(self._placed))
        self._lines = self._cut_lines()
        totals = [0] * len(self._moments)
        now = [Fraction(0)] * len(self._moments)
        reach = [Fraction(0)] * len(self._moments)
        for line in self._lines:
            for n, moment in enumerate(self._sum_line(line)):
                now[n] += moment
            for n in range(len(totals)):
                weight = sum(part.weights[n] for part in line.parts)
                totals[n] += weight
                reach[n] += 2 * weight * line.free
        self._reach = [float(value) for value in reach]
        self._now = [float(value) for value in now]
        self._rows = [
            _Row(
                n,
                limit.slope,
                limit.constant,
                limit.constant * totals[n] - limit.most,
                float(abs(limit.slope) * max(totals[0], 1)),
            )
            for limit in self._container.limits
            if limit.axis == self._axis
            for n, after in enumerate(self._moments)
            if after < 0 or limit.every_stop
        ]

    # Cutting

    def _cut_lines(self) -> list[_Line]:
        """Cut the load in lines that do not depend on each other."""
        container = self._container
        levels: dict[int, list[int]] = {}
        for n, placed in enumerate(self._placed):
            levels.setdefault(container.find_level(placed.y), []).append(n)

        lines = []
        for members in levels.values():
            for group in self._cut_across(members):
                lines.append(self._make_line(group))
        return lines

    def _cut_across(self, members: list[int]) -> list[list[int]]:
        """Cut along the other axis, if the order to load accepts it."""
        groups = self._cut(members, self._other)
        direction = self._get_direction(self._other)
        if direction:
            ordered = groups[::direction]
            earliest = [self._get_stops(group) for group in ordered]
            for n, (low, _) in enumerate(earliest):
                if any(high > low for _, high in earliest[n + 1 :]):
                    return [members]
        return groups

    def _cut(self, members: list[int], axis: int) -> list[list[int]]:
        """Return groups that no line across the axis cuts, from the start."""
        ordered = sorted(members, key=lambda n: self._placed[n][1 + axis])
        gaps = self._gaps
        # Where the gap of each box begins, or the one of something that goes later.
        limits: list[float | Fraction] = []
        limit: float | Fraction = inf
        for n in reversed(ordered):
            limit = min(limit, self._placed[n][1 + axis] - gaps[n])
            limits.append(limit)
        groups: list[list[int]] = []
        end: float | Fraction = -inf
        end_of_gap: float | Fraction = -inf
        for n, limit in zip(ordered, reversed(limits), strict=True):
            start = self._placed[n][1 + axis]
            if not groups or (start >= end_of_gap and limit >= end):
                groups.append([])
            groups[-1].append(n)
            end = max(end, start + self._placed[n][4 + axis])
            end_of_gap = max(end_of_gap, start + self._placed[n][4 + axis] + gaps[n])
        return groups

    def _get_direction(self, axis: int) -> int:
        """Tell if the door is at the end of the axis (1), the start (-1), or no (0)."""
        door = self._container.door
        if door is None or (door is Door.FRONT) != (axis == 2):
            return 0
        return -1 if door is Door.LEFT else 1

    def _get_stops(self, members: Sequence[int]) -> tuple[int, int]:
        stops = [self._problem.boxes[self._placed[n].box].stop for n in members]
        return min(stops), max(stops)

    def _make_line(self, members: list[int]) -> _Line:
        room = self._find_range(members)
        direction = self._get_direction(self._axis)
        if room is None:
            parts = [self._make_part(group) for group in self._cut(members, self._axis)]
            line = _Line(parts, Fraction(0), Fraction(0), not direction, direction)
            line.free = self._end - line.find_starts()[-1]
            return line
        part = self._make_part(members)
        part.before = part.after = 0  # the gaps are already out of its room
        low, high = room
        return _Line([part], part.start + low, high - low, False, direction)

    def _make_part(self, members: list[int]) -> _Part:
        axis = self._axis
        boxes = self._problem.boxes
        start = min(self._placed[n][1 + axis] for n in members)
        end = max(
            self._placed[n][1 + axis] + self._placed[n][4 + axis] for n in members
        )
        weights = [0] * len(self._moments)
        moments = [Fraction(0)] * len(self._moments)
        for n in members:
            box = boxes[self._placed[n].box]
            moment = box.weight * (_get_center(self._placed[n], axis) - 2 * start)
            for i, after in enumerate(self._moments):
                if after < 0 or box.stop > after:
                    weights[i] += box.weight
                    moments[i] += moment
        low, high = self._get_stops(members)
        part = _Part(
            members, Fraction(start), Fraction(end - start), weights, moments, low, high
        )
        for n in members:
            placed, gap = self._placed[n], self._gaps[n]
            if gap:
                first = placed[1 + axis]
                part.before = max(part.before, gap - (first - start))
                part.after = max(part.after, gap - (end - first - placed[4 + axis]))
        return part

    def _find_range(self, members: list[int]) -> tuple[Fraction, Fraction] | None:
        """Return how far some boxes can move back and on, or None if they are free.

        They are free when no obstacle is on their way, at any height.
        """
        a, b = 1 + self._axis, 1 + self._other  # in a box; one less in a region
        boxes = [self._placed[n] for n in members]
        gaps = [self._gaps[n] for n in members]
        near = [
            (region, p, distance)
            for region, other in self._obstacles
            for p, gap in zip(boxes, gaps, strict=True)
            for distance in (get_distance(gap, other),)
            if p[b] < region[b + 2] + distance
            and p[b] + p[b + 3] > region[b - 1] - distance
        ]
        if not near:
            return None

        back = Fraction(min(p[a] - gap for p, gap in zip(boxes, gaps, strict=True)))
        on = Fraction(
            self._end
            - max(p[a] + p[a + 3] + gap for p, gap in zip(boxes, gaps, strict=True))
        )
        for region, p, distance in near:
            start, end = p[a], p[a] + p[a + 3]
            if p.y < region[4] and p.y + p.height > region[1]:
                if region[a - 1] >= end:
                    on = min(on, Fraction(region[a - 1] - end - distance))
                else:
                    back = min(back, Fraction(start - region[a + 2] - distance))
            elif p.y == region[4] and get_shared_base(region, p.region):
                return Fraction(0), Fraction(0)  # what holds it does not move
        return -back, on

    # Looking for a better order

    def _sum_line(self, line: _Line) -> list[Fraction]:
        """Return the moments of a line that is pushed to its start."""
        totals = [Fraction(0)] * len(self._moments)
        for part, start in zip(line.parts, line.find_starts(), strict=False):
            for n, moment in enumerate(part.moments):
                totals[n] += moment + 2 * start * part.weights[n]
        return totals

    def _get_excess(self, now: Sequence[float]) -> float:
        """Return how far the limits are, with the best move. It is 0 if they hold."""
        return _find_excess(self._rows, now, self._reach)

    def solve(self) -> tuple[Placed, ...] | None:
        excess = self._get_excess(self._now)
        while True:
            excess = self._reorder(excess)
            if excess <= 0:
                return self._finish()
            better = self._exchange(excess)
            if better is None:
                return None
            excess = better

    def _reorder(self, excess: float) -> float:
        """Change the places of the parts while it helps."""
        is_better = True
        while excess > 0 and is_better and self._tries < MOST_TRIES:
            is_better = False
            for line in self._lines:
                for change in _get_changes(line):
                    self._tries += 1
                    self._spend(3 + 2 * len(self._rows))
                    if self._tries > MOST_TRIES:
                        return excess
                    # With gaps, the room that is left can also change.
                    old = line.free, self._reach
                    is_simple = len(change) == 1 and not self._has_gaps
                    before = None if is_simple else self._sum_line(line)
                    moments = self._try_change(line, change, before)
                    if moments is None:
                        continue
                    if line.free < 0:
                        _make(line, change)
                        line.free, self._reach = old
                        continue
                    new_excess = self._get_excess(moments)
                    if new_excess < excess - ALMOST:
                        excess = new_excess
                        self._now = moments
                        is_better = True
                        if excess <= 0:
                            return excess
                    else:
                        _make(line, change)
                        line.free, self._reach = old
        return excess

    def _try_change(
        self, line: _Line, change: tuple[int, ...], before: list[Fraction] | None
    ) -> list[float] | None:
        """Make a change and return the new moments, or None if it cannot be made."""
        if before is None:
            part = line.parts[change[0]]
            old = part.moments
            _mirror(part)
            return [
                now + float(new - was)
                for now, new, was in zip(self._now, part.moments, old, strict=True)
            ]
        self._spend(len(line.parts))
        if line.direction and not _can_swap(line, *change):
            return None
        _make(line, change)
        after = self._sum_line(line)
        if self._has_gaps:
            free = self._end - line.find_starts()[-1]
            self._reach = [
                reach + 2 * sum(part.weights[n] for part in line.parts) * more
                for more in (float(free - line.free),)
                for n, reach in enumerate(self._reach)
            ]
            line.free = free
        return [
            now + float(new - was)
            for now, new, was in zip(self._now, after, before, strict=True)
        ]

    def _exchange(self, excess: float) -> float | None:
        """Exchange two boxes with the same size, and return the new excess."""
        boxes = self._problem.boxes
        placed = self._place(Fraction(0))
        by_size: dict[tuple[int, ...], list[int]] = {}
        for n, p in enumerate(placed):
            box = boxes[p.box]
            by_size.setdefault((*p.size, box.stop, box.gap), []).append(n)
        for members in by_size.values():
            if len({boxes[placed[n].box].weight for n in members}) < 2:
                continue
            for i, n in enumerate(members):
                for m in members[i + 1 :]:
                    one, other = placed[n], placed[m]
                    first, second = boxes[one.box], boxes[other.box]
                    if first.weight == second.weight:
                        continue
                    if one.size not in second.sizes or one.size not in first.sizes:
                        continue
                    self._tries += 1
                    self._spend(3 + 2 * len(self._rows))
                    if self._tries > MOST_TRIES:
                        return None
                    change = (second.weight - first.weight) * (
                        _get_center(one, self._axis) - _get_center(other, self._axis)
                    )
                    moments = [
                        now + float(change) if after < 0 or first.stop > after else now
                        for now, after in zip(self._now, self._moments, strict=True)
                    ]
                    if self._get_excess(moments) >= excess - ALMOST:
                        continue
                    new = list(placed)
                    new[n] = one._replace(box=other.box)
                    new[m] = other._replace(box=one.box)
                    if not self._follows_rules(new):
                        continue
                    old = self._placed, self._lines, self._now, self._rows
                    old_reach = self._reach
                    self._placed = tuple(new)
                    self._measure()
                    new_excess = self._get_excess(self._now)
                    if new_excess < excess - ALMOST:
                        return new_excess
                    self._placed, self._lines, self._now, self._rows = old
                    self._reach = old_reach
        return None

    def _follows_rules(self, placed: list[Placed]) -> bool:
        has_limits = any(
            level.max_weight is not None for level in self._container.levels
        )
        if not self._problem.has_physics and not has_limits:
            return True
        self._spend((len(placed) + len(self._container.fixed)) ** 2)
        return follows_rules(self._problem, placed, self._container)

    # Moving

    def _finish(self) -> tuple[Placed, ...] | None:
        """Move everything as little as possible, and check it with exact numbers."""
        now = [Fraction(0)] * len(self._moments)
        reach = [Fraction(0)] * len(self._moments)
        for line in self._lines:
            for n, moment in enumerate(self._sum_line(line)):
                now[n] += moment
                weight = sum(part.weights[n] for part in line.parts)
                reach[n] += 2 * weight * line.free
        low, high = Fraction(0), Fraction(1)
        for row in self._rows:
            slope = row.slope * reach[row.moment]
            left = -row.slope * now[row.moment] - row.rest
            if slope > 0:
                high = min(high, left / slope)
            elif slope < 0:
                low = max(low, left / slope)
            elif left < 0:
                return None
        if low > high:
            return None
        for digits in range(FINEST + 1):
            step = Fraction(1, 10**digits)
            for t in (low, (low + high) / 2, high):
                for up in (True, False):
                    placed = self._place(t, step, up)
                    if self._is_inside(placed):
                        return placed
        return None

    def _is_inside(self, placed: tuple[Placed, ...]) -> bool:
        self._spend(len(placed))
        limits = tuple(x for x in self._container.limits if x.axis == self._axis)
        container = replace(self._container, limits=limits)
        return follows_limits(self._problem, container, placed)

    def _place(
        self, t: Fraction, step: Fraction | None = None, up: bool = True
    ) -> tuple[Placed, ...]:
        """Return the boxes with each line moved along a part of its room."""
        axis = self._axis
        new = list(self._placed)
        for line in self._lines:
            move = t * line.free
            if step is not None:
                count = move / step
                move = (ceil(count) if up else floor(count)) * step
                if move > line.free:
                    move = floor(line.free / step) * step
            for part, first in zip(line.parts, line.find_starts(), strict=False):
                start = first + move
                for n in part.members:
                    p = self._placed[n]
                    inside = p[1 + axis] - part.start
                    if part.is_mirrored:
                        inside = part.length - inside - p[4 + axis]
                    values = list(p)
                    values[1 + axis] = _simplify(start + inside)
                    new[n] = Placed(*values)
        return tuple(new)

    # Taking out

    def choose_out(self) -> list[int]:
        """Return the boxes that have to go out, by a quick estimate."""
        boxes = self._problem.boxes
        placed = self._place(Fraction(0))
        free = {
            n: line.free for line in self._lines for p in line.parts for n in p.members
        }
        rows = self._rows
        now, reach = self._now[:], self._reach[:]
        excess = self._get_excess(now)

        def without(
            n: int, sign: int = 1
        ) -> tuple[list[_Row], list[float], list[float]]:
            box = boxes[placed[n].box]
            weight = sign * box.weight
            center = float(_get_center(placed[n], self._axis))
            room = 2 * float(free[n])
            is_in = [after < 0 or box.stop > after for after in self._moments]
            return (
                [
                    row._replace(rest=row.rest - row.constant * weight)
                    if is_in[row.moment]
                    else row
                    for row in rows
                ],
                [
                    a - weight * center if i else a
                    for a, i in zip(now, is_in, strict=True)
                ],
                [
                    a - weight * room if i else a
                    for a, i in zip(reach, is_in, strict=True)
                ],
            )

        self._spend(len(placed) * (5 + 3 * len(rows)))
        gains = []
        for n, p in enumerate(placed):
            left = _find_excess(*without(n))
            worth = boxes[p.box].worth
            gains.append((left > 0, worth if left <= 0 else 0, left - excess, n))
        best = min(gains)
        if not best[0]:
            return [best[-1]]

        # None is enough alone: first the ones that help more for their volume,
        # from what matters least.
        def get_turn_to_go_out(
            gain: tuple[bool, int, float, int],
        ) -> tuple[int, float, int]:
            *_, change, n = gain
            box = boxes[placed[n].box]
            return -box.priority, change / box.volume, n

        order = sorted(gains, key=get_turn_to_go_out)
        out: list[int] = []
        for *_, n in order[:-1]:
            new = without(n)
            left = _find_excess(*new)
            self._spend(5 + 3 * len(rows))
            if left < excess:
                rows, now, reach = new
                excess = left
                out.append(n)
                if excess <= 0:
                    break
        for n in out[:-1]:  # some of the first ones can be not needed any more
            new = without(n, -1)
            if excess <= 0 and _find_excess(*new) <= 0:
                rows, now, reach = new
                out.remove(n)
        return out or [order[0][-1]]


def _find_excess(
    rows: Sequence[_Row], now: Sequence[float], reach: Sequence[float]
) -> float:
    """Return the largest excess of some rows, for the t that makes it the smallest."""
    options = {0.0, 1.0}
    for row in rows:
        slope = row.slope * reach[row.moment]
        if slope:
            root = -(row.slope * now[row.moment] + row.rest) / slope
            if 0 < root < 1:
                options.add(root)
    best = inf
    for t in options:
        worst = max(
            (row.slope * (now[row.moment] + t * reach[row.moment]) + row.rest)
            / row.scale
            for row in rows
        )
        best = min(best, worst)
    return best if best > ALMOST else 0.0


def _get_changes(line: _Line) -> Iterator[tuple[int, ...]]:
    """Yield the changes of a line: one part to mirror, or two to exchange."""
    count = len(line.parts)
    if line.can_mirror:
        for n in range(count):
            yield (n,)
    for n in range(count - 1):
        yield n, n + 1
    if count <= FEW_PARTS:
        for n in range(count):
            for m in range(n + 2, count):
                yield n, m


def _make(line: _Line, change: tuple[int, ...]) -> None:
    """Make a change. To make it again is to undo it."""
    if len(change) == 1:
        _mirror(line.parts[change[0]])
    else:
        first, second = change
        parts = line.parts
        parts[first], parts[second] = parts[second], parts[first]


def _mirror(part: _Part) -> None:
    part.is_mirrored = not part.is_mirrored
    part.before, part.after = part.after, part.before
    part.moments = [
        2 * part.length * weight - moment
        for weight, moment in zip(part.weights, part.moments, strict=True)
    ]


def _can_swap(line: _Line, first: int, second: int) -> bool:
    """Tell if two parts of a line with a door can change places.

    What gets nearer the door cannot be of a later stop than what it leaves behind.
    """
    parts = line.parts[first : second + 1]
    if line.direction < 0:
        parts = parts[::-1]
    back, *middle, front = parts  # the front one goes to the back
    others = (back, *middle)
    if any(front.lowest_stop < part.highest_stop for part in others):
        return False
    return all(back.highest_stop <= part.lowest_stop for part in middle)


def _simplify(value: Fraction) -> int:
    """Return a whole number if it is one. The others stay as they are."""
    if value.denominator == 1:
        return value.numerator
    return value  # type: ignore[return-value]
