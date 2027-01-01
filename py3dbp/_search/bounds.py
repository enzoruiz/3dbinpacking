"""What no plan can do better than.

The bounds forget the physical rules and the order to load the boxes. The rules only
take plans away, so what no plan can do without them, no plan can do with them.
"""

from collections.abc import Iterable, Sequence
from dataclasses import replace
from fractions import Fraction
from math import gcd
from operator import attrgetter
from typing import NamedTuple

from .._spaces import Space
from .problem import Box, Container, Problem, Size, accepts, holds

LARGEST_SUM = 200_000  # above it, adding up sides one by one is too slow
MOST_PRIORITIES = 4  # how many to look at closely
MOST_COMPARISONS = 20_000  # of two boxes in one container, to find rivals


class Bounds(NamedTuple):
    """What is proved about all the plans, when one of them is known.

    With only one priority, the cost is also for the plans that place more.
    """

    worth: int  # no plan places more: see Problem.priorities
    cost: int  # no plan with the same volume of each priority costs less


class _Pieces(NamedTuple):
    """Equal things that take some room and are worth something."""

    value: int
    size: int
    number: int


def get_bounds(problem: Problem, placed_worth: int) -> Bounds:
    """Return bounds that are true for a plan that places that much."""
    rooms = get_rooms(problem)
    capacities = get_capacities(problem, rooms)
    placed = problem.split(placed_worth)
    worth = _get_volume(problem, capacities)
    if problem.has_priorities:
        bounds = _bound_priorities(problem, worth, placed)
        worth = problem.join(_get_best(problem, placed, bounds))
    return Bounds(worth, get_lowest_cost(problem, rooms, capacities, placed))


def get_volume_bounds(
    problem: Problem, placed_worth: int, bounds: Bounds
) -> tuple[int, tuple[int, ...]]:
    """Return the most volume of any plan, and the most of each priority.

    The one of a priority is for the plans with the given volumes of all that matters
    more. The bounds must be true for the plan that places that much.
    """
    if not problem.has_priorities:
        return bounds.worth, (bounds.worth,) * len(problem.priorities)

    volume = _get_volume(problem, get_capacities(problem, get_rooms(problem)))
    placed = problem.split(placed_worth)
    found = _bound_priorities(problem, volume, placed)
    # The bound of the worth says nothing of a priority after the first difference.
    best = problem.split(bounds.worth)
    for n, (most, now) in enumerate(zip(best, placed, strict=True)):
        found[n] = min(found[n], most)
        if most != now:
            break
    if bounds.worth < problem.worth:  # something stays out for sure
        volume = min(volume, problem.volume - min(box.volume for box in problem.boxes))
    return volume, tuple(found)


def _get_best(
    problem: Problem, placed: Sequence[int], bounds: Sequence[int]
) -> list[int]:
    """Return volumes of each priority that no plan can be better than."""
    for n, (now, most) in enumerate(zip(placed, bounds, strict=True)):
        if now < most:
            return [*placed[:n], most, *problem.priorities[n + 1 :]]
    return list(placed)


def _bound_priorities(
    problem: Problem, volume: int, placed: Sequence[int]
) -> list[int]:
    """Return the most volume of each priority, with what is placed of those before."""
    limits = [c.max_weight for c in problem.containers if c.max_weight is not None]
    weight = None
    if len(limits) == len(problem.containers):
        counts = [container.count for container in problem.containers]
        weight = _add_largest(limits, counts, problem)

    bounds = []
    before = 0  # the volume of all that matters more
    looked_at = 0
    for n, (now, total) in enumerate(zip(placed, problem.priorities, strict=True)):
        boxes = tuple(box for box in problem.boxes if box.priority == n)
        most = min(total, volume - before)
        if now < most and weight is not None:
            pieces = _sort([_Pieces(b.volume, b.weight, b.count) for b in boxes])
            most = min(most, _fill(pieces, max(weight, 0)))
        if now < most and looked_at < MOST_PRIORITIES:
            # Without the other boxes, a plan is still a plan.
            looked_at += 1
            most = min(most, _get_most(problem, boxes))
            if now < most and 0 < n < len(placed) - 1:
                up_to = tuple(box for box in problem.boxes if box.priority <= n)
                most = min(most, _get_most(problem, up_to) - before)
        if now < most:
            most = max(now, _round_down(boxes, most))
        bounds.append(most)
        before += now
        if weight is not None:
            weight -= _get_lowest_weight(boxes, total - now)
    return bounds


def _get_most(problem: Problem, boxes: tuple[Box, ...]) -> int:
    """Return the volume that no plan with only these boxes can be over."""
    if not boxes:
        return 0
    part = replace(problem, boxes=boxes)
    return _get_volume(part, get_capacities(part, get_rooms(part)))


def _round_down(boxes: Sequence[Box], volume: int) -> int:
    """Return the largest sum of volumes of different boxes that is not over another."""
    unit = gcd(*(box.volume for box in boxes)) or 1
    most = volume // unit
    if most > LARGEST_SUM:
        return volume
    sums = add_up(([box.volume // unit] for box in boxes for _ in box.items), most)
    return get_largest_sum(sums, most) * unit


def add_up(choices: Iterable[Iterable[int]], limit: int) -> int:
    """Return a number whose bit n tells if n is a sum of the choices, up to a limit.

    Each choice adds one of its numbers, or nothing. No number has more bits than the
    limit, so the memory does not depend on how many choices there are.
    """
    every_bit = (1 << (limit + 1)) - 1
    sums = 1
    for numbers in choices:
        more = sums
        for number in numbers:
            if number <= limit:
                # Without the bits that would go over the limit.
                more |= (sums & (every_bit >> number)) << number
        sums = more
        if sums == every_bit:
            break
    return sums


def get_largest_sum(sums: int, limit: int) -> int:
    return (sums & ((1 << (limit + 1)) - 1)).bit_length() - 1


def get_furthest_end(sums: int, starts: Iterable[int], limit: int) -> int:
    """Return where a box can end, at most, in a row that begins at any of the starts.

    It is 0 when no box fits.
    """
    furthest = 0
    for start in starts:
        if start < limit and (length := get_largest_sum(sums, limit - start)):
            furthest = max(furthest, start + length)
    return furthest


def get_free_volume(room: Size, taken: Iterable[Space], floor: int = 0) -> int:
    """Return what some regions leave free in a room that begins at the corner.

    The room goes from the floor up to its height.
    """
    free = room[0] * (room[1] - floor) * room[2]
    for x1, y1, z1, x2, y2, z2 in taken:
        width = min(x2, room[0]) - x1
        height = min(y2, room[1]) - max(y1, floor)
        depth = min(z2, room[2]) - z1
        if width > 0 and height > 0 and depth > 0:
            free -= width * height * depth
    return free


def get_rooms(problem: Problem) -> list[Size]:
    """Return the size that each container can really use.

    Any plan can be pushed to the corner until every box touches another one, a taken
    region or the wall, on its three low sides. Then each box ends at a sum of sides of
    different boxes, counted from the wall or from the end of a taken region. So over
    the largest of those that fits there are no boxes.
    """
    axes = []
    for axis in range(3):
        lengths = [container.size[axis] for container in problem.containers]
        longest = max(lengths, default=0)
        if longest > LARGEST_SUM:
            axes.append(lengths)
            continue
        sums = _add_up_sides(problem, axis, longest)
        starts = [
            {0, *(region[axis + 3] for region in container.taken)}
            for container in problem.containers
        ]
        axes.append(
            [
                get_furthest_end(sums, ends, length)
                for ends, length in zip(starts, lengths, strict=True)
            ]
        )
    return list(zip(*axes, strict=True))


def _add_up_sides(problem: Problem, axis: int, limit: int) -> int:
    return add_up(
        (
            sides
            for box in problem.boxes
            for sides in [{size[axis] for size in box.sizes}] * box.count
        ),
        limit,
    )


def _get_level_volumes(problem: Problem, room: Size, container: Container) -> list[int]:
    """Return the volume that each level can hold, at most, whatever it weighs."""
    width, height, depth = room
    if len(container.levels) == 1:
        return [get_free_volume(room, container.taken)]

    volumes = []
    for level in container.levels:
        top = min(level.ceiling, height)
        if top <= level.floor:
            volumes.append(0)
            continue
        if top - level.floor <= LARGEST_SUM:
            ends = {level.floor, *(region[4] for region in container.taken)}
            starts = {end - level.floor for end in ends if level.floor <= end < top}
            sums = _add_up_sides(problem, 1, top - level.floor)
            top = level.floor + get_furthest_end(sums, starts, top - level.floor)
        volumes.append(
            get_free_volume((width, top, depth), container.taken, level.floor)
        )
    return volumes


def get_capacities(problem: Problem, rooms: Sequence[Size]) -> list[int]:
    """Return the volume that each container can hold, at most."""
    pieces = _sort([_Pieces(b.volume, b.weight, b.count) for b in problem.boxes])
    capacities = []
    for room, container in zip(rooms, problem.containers, strict=True):
        capacity = 0
        volumes = _get_level_volumes(problem, room, container)
        for level, volume in zip(container.levels, volumes, strict=True):
            if level.max_weight is not None:
                volume = min(volume, _fill(pieces, level.max_weight))
            capacity += volume
        if container.max_weight is not None:
            capacity = min(capacity, _fill(pieces, container.max_weight))
        capacities.append(capacity)

    # What a container holds is also a sum of volumes of different boxes.
    unit = gcd(*(box.volume for box in problem.boxes)) or 1
    most = max(capacities, default=0) // unit
    if most > LARGEST_SUM:
        return capacities
    sums = add_up(
        ([box.volume // unit] for box in problem.boxes for _ in box.items), most
    )
    return [get_largest_sum(sums, capacity // unit) * unit for capacity in capacities]


def _get_volume(problem: Problem, capacities: Sequence[int]) -> int:
    containers = problem.containers
    counts = [container.count for container in containers]
    volume = min(problem.volume, _add_largest(capacities, counts, problem))

    limits = [c.max_weight for c in containers if c.max_weight is not None]
    if len(limits) == len(containers):
        pieces = _sort([_Pieces(b.volume, b.weight, b.count) for b in problem.boxes])
        volume = min(volume, _fill(pieces, _add_largest(limits, counts, problem)))
    return volume


def get_lowest_cost(
    problem: Problem,
    rooms: Sequence[Size],
    capacities: Sequence[int],
    placed: Sequence[int],
) -> int:
    """Return a cost that no plan with these volumes of each priority can be under.

    With only one priority, it is also for the plans with more volume.
    """
    volume = sum(placed)
    if volume <= 0:
        return 0

    lowest = _cover(problem, capacities, volume)
    weight = 0
    complete: list[Box] = []  # the boxes that cannot stay out
    for n, (now, total) in enumerate(zip(placed, problem.priorities, strict=True)):
        boxes = [box for box in problem.boxes if box.priority == n]
        weight += _get_lowest_weight(boxes, total - now)
        if boxes and total - now < min(box.volume for box in boxes):
            complete += boxes
    if weight > 0:
        limits = [
            weight if container.max_weight is None else container.max_weight
            for container in problem.containers
        ]
        lowest = max(lowest, _cover(problem, limits, weight))

    if complete:
        lowest = max(lowest, _separate(problem, rooms, complete))
    return lowest


def _get_lowest_weight(boxes: Sequence[Box], left_out: int) -> int:
    """Return what some boxes weigh, at least, without some volume of them."""
    by_volume = _sort([_Pieces(box.weight, box.volume, box.count) for box in boxes])
    return sum(box.weight * box.count for box in boxes) - _fill(by_volume, left_out)


def _cover(problem: Problem, capacities: Sequence[int], needed: int) -> int:
    """Return the lowest cost of containers that together have what is needed."""
    # One container never helps with more than all that is needed.
    kinds = [
        (min(capacity, needed), container.cost, container.count)
        for capacity, container in zip(capacities, problem.containers, strict=True)
    ]
    if problem.max_containers == 1:
        return min(
            (cost for capacity, cost, _ in kinds if capacity == needed), default=0
        )

    # The fewest containers are the largest ones, and they cost the cheapest at least.
    number = 0
    missing = needed
    for capacity, _, count in sorted(kinds, reverse=True):
        if missing <= 0 or capacity == 0:
            break
        used = min(count, -(-missing // capacity))
        number += used
        missing -= used * capacity
    lowest = _add_cheapest(problem, number)

    # In parts: buy all, and give back the most cost with what is not needed.
    spare = sum(capacity * count for capacity, _, count in kinds) - needed
    if spare >= 0:
        returned = _sort([_Pieces(cost, capacity, n) for capacity, cost, n in kinds])
        total = sum(cost * count for _, cost, count in kinds)
        lowest = max(lowest, total - _fill(returned, spare))
    return lowest


def _separate(problem: Problem, rooms: Sequence[Size], needed: Sequence[Box]) -> int:
    """Return the lowest cost when all the needed boxes are in, looking at rivals.

    Rivals are boxes that cannot share any container, so each one needs its own. Two
    boxes in a container are one after the other on some axis. So they cannot share it
    when their shortest sides are too long together on every axis, when their groups go
    apart, or when no container accepts both.
    """
    shapes = [
        (rooms[n], container.max_weight, container)
        for n, container in enumerate(problem.containers)
    ]
    boxes = [
        (box, _get_shortest_sides(box))
        for box in sorted(needed, key=attrgetter("volume"), reverse=True)
    ]
    comparisons = 0

    def can_share(one: tuple[Box, Size], other: tuple[Box, Size]) -> bool:
        nonlocal comparisons
        if problem.are_apart(one[0], other[0]):
            return False
        weight = one[0].weight + other[0].weight
        a, b, c = one[1]
        d, e, f = other[1]
        for (width, height, depth), max_weight, container in shapes:
            comparisons += 1
            if comparisons > MOST_COMPARISONS:
                return True  # not known, and fewer rivals is always safe
            if not accepts(container, one[0]) or not accepts(container, other[0]):
                continue
            if max_weight is None or weight <= max_weight:
                if a + d <= width or b + e <= height or c + f <= depth:
                    return True
        return False

    rivals: list[tuple[Box, Size]] = []
    for box in boxes:
        if comparisons > MOST_COMPARISONS:
            break
        if not any(can_share(box, rival) for rival in rivals):
            rivals += [box] * (1 if can_share(box, box) else box[0].count)

    by_cost = sorted(problem.containers, key=attrgetter("cost"))
    own_cost = {box: _get_own_cost(by_cost, box) for box in needed}
    return max(
        _add_cheapest(problem, len(rivals)),
        sum(own_cost[box] for box, _ in rivals),
        max(own_cost.values()),
    )


def _get_shortest_sides(box: Box) -> Size:
    width, height, depth = (min(sides) for sides in zip(*box.sizes, strict=True))
    return width, height, depth


def _get_own_cost(by_cost: Sequence[Container], box: Box) -> int:
    """Return the cost of the cheapest container that holds a box."""
    return next((c.cost for c in by_cost if holds(c, box)), 0)


def _add_cheapest(problem: Problem, number: int) -> int:
    total = 0
    for container in sorted(problem.containers, key=attrgetter("cost")):
        used = min(container.count, number)
        total += used * container.cost
        number -= used
    return total


def _add_largest(values: Iterable[int], counts: Iterable[int], problem: Problem) -> int:
    """Add up the value of the best containers that a plan can use together."""
    total = 0
    left = problem.max_containers
    for value, count in sorted(zip(values, counts, strict=True), reverse=True):
        used = min(count, left)
        total += used * value
        left -= used
    return total


def _sort(pieces: Iterable[_Pieces]) -> list[_Pieces]:
    """Put first what is worth more for its size."""
    pieces = list(pieces)
    free = [piece for piece in pieces if piece.size == 0]
    others = [piece for piece in pieces if piece.size]
    others.sort(key=lambda piece: Fraction(piece.value, piece.size), reverse=True)
    return free + others


def _fill(pieces: Iterable[_Pieces], room: int) -> int:
    """Return the most value that fits in a room when pieces can be cut.

    The pieces must be sorted. Without cuts the value is a whole number and is not
    more than this, so it can be rounded down.
    """
    total = 0
    for value, size, number in pieces:
        if size * number > room:
            return total + value * room // size
        total += value * number
        room -= size * number
    return total
