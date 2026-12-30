"""The way of each box to the door, and the order to load them.

One box has to go in before another one when the other rests on it, or when the other
closes its way: the room between the box and the door, as wide and as high as the box.
The boxes of a later stop go in first. So a packing can be loaded when these two things
are true:

- What goes before a box is never of an earlier stop.
- Among the boxes of the same stop there is no circle, where each one goes before the
  next one and the last before the first. A circle cannot mix two stops, because the
  stop can only go down.

Everything here looks at the container as if the door was in front. So the axes of a
turned region are the side, the height and how near the door it is.
"""

from collections import Counter
from collections.abc import Iterator, Sequence
from heapq import heapify, heappop, heappush

from .._spaces import Space
from ..models import Door
from .budget import Budget

MOST_STEPS = 2_000  # to give the stops to the places of a packing


def turn(door: Door, region: Space) -> Space:
    """Return a region as it is seen when the door is in front."""
    x1, y1, z1, x2, y2, z2 = region
    if door is Door.FRONT:
        return region
    if door is Door.RIGHT:
        return z1, y1, x1, z2, y2, x2
    return z1, y1, -x2, z2, y2, -x1


def get_shadow(door: Door, region: Space, size: tuple[int, int, int]) -> Space:
    """Return a region and all the room behind it, up to the wall opposite the door.

    A new box can go in and out if and only if it is not in the shadow of a fixed one.
    reasons.py has the same for the bins of the caller.
    """
    x1, y1, z1, x2, y2, z2 = region
    if door is Door.FRONT:
        return x1, y1, 0, x2, y2, z2
    if door is Door.RIGHT:
        return 0, y1, z1, x2, y2, z2
    return x1, y1, z1, size[0], y2, z2


def find_links(turned: Sequence[Space]) -> list[int]:
    """Return what has to go in before each box, as a number with a bit for each one."""
    before = [0] * len(turned)
    order = sorted(range(len(turned)), key=lambda n: turned[n][0])
    for i, n in enumerate(order):
        _, b1, c1, a2, b2, c2 = turned[n]
        for m in order[i + 1 :]:
            d1, e1, f1, _, e2, f2 = turned[m]
            if d1 >= a2:
                break
            if e1 < b2 and e2 > b1:  # one is nearer the door
                if f1 >= c2:
                    before[m] |= 1 << n
                else:
                    before[n] |= 1 << m
            elif f1 < c2 and f2 > c1:
                if e1 == b2:
                    before[m] |= 1 << n
                elif e2 == b1:
                    before[n] |= 1 << m
    return before


def find_order(turned: Sequence[Space], stops: Sequence[int]) -> list[int] | None:
    """Return the order to load some boxes, or None if there is none.

    Among those that can go next, the first is the farthest from the door, and then the
    lowest.
    """
    before = find_links(turned)
    after: list[list[int]] = [[] for _ in turned]
    missing = [0] * len(turned)
    for n, others in enumerate(before):
        for m in _get_bits(others):
            if stops[m] < stops[n]:
                return None
            if stops[m] == stops[n]:
                after[m].append(n)
                missing[n] += 1

    order: list[int] = []
    for stop in sorted(set(stops), reverse=True):
        ready = [
            (_get_place(turned[n]), n)
            for n in range(len(turned))
            if stops[n] == stop and not missing[n]
        ]
        heapify(ready)
        while ready:
            _, n = heappop(ready)
            order.append(n)
            for m in after[n]:
                missing[m] -= 1
                if not missing[m]:
                    heappush(ready, (_get_place(turned[m]), m))
    return order if len(order) == len(turned) else None


def share_stops(
    turned: Sequence[Space],
    kinds: Sequence[int],
    stops: Sequence[int],
    budget: Budget,
) -> list[int] | None:
    """Exchange the stops of equal boxes, so that all of them can be loaded.

    Boxes with the same kind can take the place of each other. Return the new stop of
    each place, or None if no way was found. There can be one, because it stops looking
    after some steps.
    """
    before = find_links(turned)
    places = sorted(range(len(turned)), key=lambda n: _get_place(turned[n]))
    wanted = {
        stop: Counter(k for k, s in zip(kinds, stops, strict=True) if s == stop)
        for stop in set(stops)
    }
    sequence = sorted(stops, reverse=True)
    found = [0] * len(turned)
    failed: set[int] = set()  # the places that were filled when there was no way on

    # Fill the places in an order in which they can be loaded, the last stop first.
    path: list[tuple[int, Iterator[int]]] = []
    filled = 0

    def get_options() -> Iterator[int]:
        left = wanted[sequence[len(path)]]
        return iter(
            [
                n
                for n in places
                if not filled >> n & 1 and left[kinds[n]] and not before[n] & ~filled
            ]
        )

    options = get_options()
    for _ in range(MOST_STEPS):
        budget.spend(len(places))
        n = next(options, None)
        if n is None:
            failed.add(filled)
            if not path:
                return None
            n, options = path.pop()
            filled &= ~(1 << n)
            wanted[found[n]][kinds[n]] += 1
            continue
        if filled | 1 << n in failed:
            continue
        found[n] = sequence[len(path)]
        wanted[found[n]][kinds[n]] -= 1
        path.append((n, options))
        filled |= 1 << n
        if len(path) == len(places):
            return found
        options = get_options()
    return None


# A placed block that can matter: its number, its turned region and its stop.
_Near = tuple[int, int, int, int, int, int, int, int]


class Doorway:
    """What goes in before what, among the blocks that are placed in a container.

    A block of several boxes counts as one: its boxes go in one after another.
    """

    __slots__ = ("_after", "_placed", "_stops", "door")

    def __init__(self, door: Door, stops: Sequence[int]) -> None:
        self.door = door
        self._stops = stops  # of each kind of box
        self._placed: list[_Near] = []
        # For each block, a bit for itself and for each one of the same stop that goes
        # in after it, directly or not.
        self._after: list[int] = []

    def copy(self) -> "Doorway":
        new = Doorway(self.door, self._stops)
        new._placed = self._placed.copy()
        new._after = self._after.copy()
        return new

    def look_at(self, space: Space) -> "Passage":
        """Look at what can matter to a block that goes inside an empty space."""
        a1, b1, _, a2, b2, _ = turn(self.door, space)
        near = [
            placed
            for placed in self._placed
            if placed[1] < a2 and placed[4] > a1 and placed[2] <= b2 and placed[5] >= b1
        ]
        return Passage(self, near)

    def place(self, box: int, region: Space) -> None:
        """Add a block of some kind of box, which has to be allowed there."""
        turned = turn(self.door, region)
        links = self.look_at(region).find_links(turned, self._stops[box])
        assert links is not None
        before, later = links
        number = len(self._placed)
        after = 1 << number
        for n in later:
            after |= self._after[n]
        if before:
            for n, mask in enumerate(self._after):
                if mask & before:
                    self._after[n] = mask | after
        self._after.append(after)
        self._placed.append((number, *turned, self._stops[box]))

    def has_circle(self, before: int, later: list[int]) -> bool:
        """Tell if something goes after a new block, and also before it."""
        return any(self._after[n] & before for n in later)


class Passage:
    """The blocks that can matter in an empty space, to try many others in it."""

    __slots__ = ("_doorway", "_near")

    def __init__(self, doorway: Doorway, near: list[_Near]) -> None:
        self._doorway = doorway
        self._near = near

    @property
    def neighbours(self) -> int:
        """How many blocks there are to compare with."""
        return len(self._near)

    def allows(self, box: int, region: Space) -> bool:
        """Tell if there is still an order to load everything with a new block."""
        if not self._near:
            return True
        doorway = self._doorway
        links = self.find_links(turn(doorway.door, region), doorway._stops[box])
        return links is not None and not doorway.has_circle(*links)

    def find_links(self, turned: Space, stop: int) -> tuple[int, list[int]] | None:
        """Return the blocks of the same stop that go before a new one, and after it.

        The first ones are the bits of a number. It is None if the new one closes the
        way of an earlier stop, or something like that.
        """
        a1, b1, c1, a2, b2, c2 = turned
        before = 0
        later = []
        for n, d1, e1, f1, d2, e2, f2, other in self._near:
            if d1 >= a2 or d2 <= a1:
                continue
            if e1 < b2 and e2 > b1:
                is_later = f1 >= c2  # it is nearer the door
            elif (e1 == b2 or e2 == b1) and f1 < c2 and f2 > c1:
                is_later = e1 == b2  # it rests on the new one
            else:
                continue
            if other != stop:
                if is_later != (other < stop):
                    return None
            elif is_later:
                later.append(n)
            else:
                before |= 1 << n
        return before, later

    def find_spots(
        self, space: Space, box: int, region: Space
    ) -> Iterator[tuple[int, int]]:
        """Return other places (x, z) in a space where a block could be allowed.

        They are the corners of the space, and beside what is of another stop.
        """
        door = self._doorway.door
        a1, _, c1, a2, _, c2 = turn(door, space)
        d1, _, f1, d2, _, f2 = turn(door, region)
        width, depth = d2 - d1, f2 - f1
        stop = self._doorway._stops[box]
        last = a2 - width
        sides = [a1, last]
        for near in self._near:
            if near[7] != stop:
                sides += [near[4], near[1] - width]
        seen = {(d1, f1)}
        for a in sides:
            if a1 <= a <= last:
                for c in (c1, c2 - depth):
                    if (a, c) not in seen:
                        seen.add((a, c))
                        if door is Door.FRONT:
                            yield a, c
                        else:
                            yield (c if door is Door.RIGHT else -c - depth), a


def _get_place(turned: Space) -> tuple[int, int, int]:
    """Return what decides which one goes first: far from the door, and then low."""
    side, height, near, *_ = turned
    return near, height, side


def _get_bits(number: int) -> Iterator[int]:
    while number:
        lowest = number & -number
        yield lowest.bit_length() - 1
        number ^= lowest
