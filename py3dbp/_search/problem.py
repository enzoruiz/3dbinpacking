"""The problem in whole numbers, and the plans that answer it.

Whole numbers are exact and fast. All sizes share one unit, the largest that measures
every item, its gap, and where the fixed ones, the shelves and the blocked zones start
and end.
Items can always be pushed against each other or against one of those, so a bin loses
nothing by being measured in that unit, rounded down. The physical rules are the
exception: a position between two units can share the weight better. The search does not
look at those, and it never says that they are impossible: the bounds and the exhaustive
search prove things without the physical rules. The same is true for the limits on where
the weight is: balance.py moves a load to follow them.

The axes are (width, height, depth) and the height is vertical.
"""

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from fractions import Fraction
from itertools import islice
from math import gcd, lcm, prod
from typing import NamedTuple

from .._numbers import get_priority_order
from .._spaces import Space, cut, subtract, widen
from ..models import Bin, Door, Goal, Item
from .doors import get_shadow

Size = tuple[int, int, int]


@dataclass(frozen=True, slots=True)
class Box:
    """Items that are the same for the search. The first box is number 0."""

    sizes: tuple[Size, ...]  # one per different rotation
    volume: int
    weight: int
    stackable: bool
    max_load: Fraction | None  # in the unit of weight
    group: int | None  # only if there is a rule about it
    only_in: frozenset[str] | None  # the names of the containers
    stop: int  # where they go out: 0 if there are no stops
    priority: int  # 0 is what matters most
    only_on_top: frozenset[int] | None  # the only groups that can be above
    name: int | None  # only if something with that name has a max_stack
    max_stack: int | None
    gap: int  # the free room on its four sides
    worth: int  # see Problem.priorities
    items: tuple[int, ...]  # where they are in the list of the caller

    @property
    def count(self) -> int:
        return len(self.items)

    @property
    def shape(self) -> tuple[tuple[Size, ...], int]:
        """Return what matters to place it, without the physical rules."""
        return self.sizes, self.gap

    @property
    def has_stack_rules(self) -> bool:
        """Tell if it says what goes above it: some groups, or how many equal ones."""
        return self.only_on_top is not None or self.max_stack is not None


class Placed(NamedTuple):
    box: int
    x: int
    y: int
    z: int
    width: int
    height: int
    depth: int

    @property
    def size(self) -> Size:
        return self.width, self.height, self.depth

    @property
    def region(self) -> Space:
        _, x, y, z, width, height, depth = self
        return x, y, z, x + width, y + height, z + depth


class Limit(NamedTuple):
    """A limit on where the weight of a container is, along one axis.

    The moment is the sum of the weight of each box by its center, which is multiplied
    by two to be a whole number. What is fixed is already counted in most. The limit is
    only for a complete load: a part of it can break it.
    """

    axis: int
    slope: int
    constant: int
    most: int  # slope * moment + constant * weight cannot be over this
    every_stop: bool  # also with what is left after each stop


class Level(NamedTuple):
    """A part of a container between two shelves, or between one and the floor."""

    floor: int
    ceiling: int
    max_weight: int | None  # that can still go in


@dataclass(frozen=True, slots=True)
class Container:
    """Bins that are the same for the search."""

    size: Size
    volume: int  # that is empty
    max_weight: int | None  # that can still go in
    cost: int
    name: str | None  # only if a box needs it
    refused: frozenset[int]  # the groups that cannot go in, for what is fixed
    bins: tuple[int, ...]  # where they are in the list of the caller
    fixed: tuple[Placed, ...]  # already in, the lowest first
    levels: tuple[Level, ...]  # the lowest first
    taken: tuple[Space, ...]  # all that is not empty, in parts that do not overlap
    # For each region of taken, the gap that it asks for. None: no distance is needed.
    gaps: tuple[int | None, ...]
    # For each gap, the largest places for a box that has it, as in py3dbp._spaces.
    spaces: dict[int, tuple[Space, ...]]
    door: Door | None  # what the fixed ones close for the new ones is also taken
    room: tuple[Fraction, Fraction]  # the real width and depth, only if it has limits
    limits: tuple[Limit, ...]

    @property
    def count(self) -> int:
        return len(self.bins)

    def find_level(self, y: int) -> int:
        """Return the number of the level where something starts."""
        return sum(level.floor <= y for level in self.levels) - 1


class Load(NamedTuple):
    """One used bin.

    When it has limits on where the weight is, moved has the same boxes in their final
    places. They can be between two units, so there the numbers can be fractions. The
    search goes on with placed.
    """

    container: int
    placed: tuple[Placed, ...]
    moved: tuple[Placed, ...] | None = None

    @property
    def final(self) -> tuple[Placed, ...]:
        return self.placed if self.moved is None else self.moved


Plan = tuple[Load, ...]


class Score(NamedTuple):
    """How good a plan is. Lower is better, and the first field decides first."""

    unplaced_worth: int
    cost: int
    container_volume: int  # only to choose among plans with the same cost


@dataclass(frozen=True, slots=True)
class Problem:
    """Items that fit in no bin and bins that hold no item are already out."""

    boxes: tuple[Box, ...]
    fixed_boxes: tuple[Box, ...]  # with negative numbers, to count from the end
    containers: tuple[Container, ...]
    rivals: tuple[
        frozenset[int], ...
    ]  # for each group, the ones that it goes apart from
    together: frozenset[int]  # the groups that go in one container, or stay out
    max_containers: int  # how many a plan can use, at most
    min_support: Fraction
    length_unit: Fraction
    cost_unit: Fraction
    # The volume of all the boxes of each priority, the most important first.
    #
    # The worth of some boxes is one number that compares their volumes of each
    # priority, in order. It is like the number of seconds of some hours, minutes and
    # seconds: one unit of a priority is worth more than all that matters less. With
    # only one priority, the worth is the volume.
    priorities: tuple[int, ...]

    @property
    def has_priorities(self) -> bool:
        return len(self.priorities) > 1

    @property
    def worth(self) -> int:
        """The worth of all the boxes."""
        return sum(box.worth * box.count for box in self.boxes)

    def join(self, volumes: Sequence[int]) -> int:
        """Return the worth of a volume of each priority."""
        worth = 0
        for volume, most in zip(volumes, self.priorities, strict=True):
            worth = worth * (most + 1) + volume
        return worth

    def split(self, worth: int) -> tuple[int, ...]:
        """Return the volume of each priority. It is the opposite of join()."""
        volumes = []
        for most in reversed(self.priorities):
            worth, volume = divmod(worth, most + 1)
            volumes.append(volume)
        return tuple(reversed(volumes))

    @property
    def volume(self) -> int:
        """The volume of all the boxes."""
        return sum(box.volume * box.count for box in self.boxes)

    @property
    def all_boxes(self) -> tuple[Box, ...]:
        return self.boxes + self.fixed_boxes

    @property
    def has_physics(self) -> bool:
        """Tell if a box can be refused where there is room for it."""
        return self.min_support > 0 or any(
            not box.stackable or box.max_load is not None or box.has_stack_rules
            for box in self.all_boxes
        )

    @property
    def has_groups(self) -> bool:
        """Tell if some box cannot go with others, or in some container."""
        return any(
            box.group is not None or box.only_in is not None for box in self.boxes
        )

    @property
    def has_doors(self) -> bool:
        return any(container.door is not None for container in self.containers)

    @property
    def has_stops(self) -> bool:
        """Tell if some boxes go out before others."""
        return len({box.stop for box in self.boxes}) > 1

    @property
    def has_limits(self) -> bool:
        """Tell if some container has limits on where its weight is."""
        return any(container.limits for container in self.containers)

    def are_apart(self, one: Box, other: Box) -> bool:
        return one.group is not None and other.group in self.rivals[one.group]

    def score(self, plan: Plan) -> Score:
        used = [self.containers[load.container] for load in plan]
        placed = sum(self.boxes[p.box].worth for load in plan for p in load.placed)
        return Score(
            self.worth - placed,
            sum(container.cost for container in used),
            sum(container.volume for container in used),
        )


def accepts(container: Container, box: Box) -> bool:
    """Tell if a box can go in a container, whatever their sizes are."""
    return (
        box.only_in is None or container.name in box.only_in
    ) and box.group not in container.refused


def holds(container: Container, box: Box) -> bool:
    """Tell if a box fits in a container with its gap, when it is alone."""
    if container.max_weight is not None and box.weight > container.max_weight:
        return False
    return accepts(container, box) and any(
        width <= x2 - x1 and height <= y2 - y1 and depth <= z2 - z1
        for x1, y1, z1, x2, y2, z2 in container.spaces[box.gap]
        if (limit := container.levels[container.find_level(y1)].max_weight) is None
        or box.weight <= limit
        for width, height, depth in box.sizes
    )


def get_distance(gap: int, other: int | None) -> int:
    """Return how far a box with a gap has to be from something else. See Container."""
    return 0 if other is None else max(gap, other)


def get_unit(values: Iterable[Fraction]) -> Fraction:
    """Return the largest number that divides all the others exactly."""
    known = [value for value in values if value]
    if not known:
        return Fraction(1)
    denominator = lcm(*(value.denominator for value in known))
    return Fraction(gcd(*(int(value * denominator) for value in known)), denominator)


# What makes two items the same: the values of a box that come from one item.
_Same = tuple[
    tuple[Size, ...],
    int,
    bool,
    Fraction | None,
    int | None,
    frozenset[str] | None,
    int,
    int,
    frozenset[int] | None,
    int | None,
    int | None,
    int,
]


class _Kind(NamedTuple):
    """What makes two bins the same for the search."""

    size: Size
    max_weight: int | None
    cost: int
    fixed: tuple[Placed, ...]
    shelves: tuple[tuple[int, int, int | None], ...]  # height, thickness, max_weight
    zones: tuple[Space, ...]
    name: str | None
    refused: frozenset[int]
    door: Door | None
    room: tuple[Fraction, Fraction]
    limits: tuple[Limit, ...]


def make_problem(
    items: Sequence[Item],
    bins: Sequence[Bin],
    goal: Goal = Goal.FEWEST_BINS,
    min_support: Fraction = Fraction(0),
    apart: Sequence[tuple[str, str]] = (),
    together: Sequence[str] = (),
) -> Problem:
    fixed = [placement for bin in bins for placement in bin.fixed]
    everything = [*items, *(placement.item for placement in fixed)]
    lengths = [side for item in everything for side in item.size]
    lengths += [item.gap for item in everything]
    lengths += [side for placement in fixed for side in placement.position]
    for bin in bins:
        for shelf in bin.shelves:
            lengths += [shelf.height, shelf.thickness]
        for zone in bin.blocked:
            lengths += [*zone.position, *zone.size]
    length = get_unit(Fraction(side) for side in lengths)
    heaviness = get_unit(Fraction(item.weight) for item in everything)
    price = get_unit(Fraction(bin.cost) for bin in bins)

    def to_units(size: tuple[Decimal, Decimal, Decimal]) -> Size:
        width, height, depth = (int(Fraction(side) / length) for side in size)
        return width, height, depth

    def weigh(limit: Decimal | None) -> int | None:
        return None if limit is None else int(Fraction(limit) / heaviness)

    # The groups without a rule are not needed, so that more items are equal.
    named = dict.fromkeys(name for pair in apart for name in pair)
    named |= dict.fromkeys(together)
    named |= dict.fromkeys(name for i in everything for name in i.only_on_top or ())
    groups = {name: n for n, name in enumerate(named)}
    # The same with the names, which only count for max_stack.
    stacked = dict.fromkeys(i.name for i in everything if i.max_stack is not None)
    stacks = {name: n for n, name in enumerate(stacked)}
    rivals = [frozenset[int]() for _ in groups]
    for one, other in apart:
        rivals[groups[one]] |= {groups[other]}
        rivals[groups[other]] |= {groups[one]}
    names = frozenset(bin.name for bin in bins)
    given = {item.priority for item in items}
    places = sorted(given, key=get_priority_order)
    priorities = {value: n for n, value in enumerate(places)}
    needed = {name for item in items for name in item.only_in or ()}
    homes = {
        groups[name]: n
        for name in together
        for n, bin in enumerate(bins)
        if any(p.item.group == name for p in bin.fixed)
    }

    def join_equal(items: Sequence[Item]) -> tuple[Box, ...]:
        same: dict[_Same, list[int]] = {}
        for n, item in enumerate(items):
            sizes = {to_units(rotation.apply(item.size)) for rotation in item.rotations}
            weight = int(Fraction(item.weight) / heaviness)
            limit = item.max_weight_on_top
            max_load = None if limit is None else Fraction(limit) / heaviness
            group = None if item.group is None else groups.get(item.group)
            only_in = None if item.only_in is None else names.intersection(item.only_in)
            shape = tuple(sorted(sizes))
            stop = item.stop or 0
            priority = priorities.get(item.priority, 0)  # a fixed one can have another
            accepted = item.only_on_top
            on_top = None
            if accepted is not None:
                on_top = frozenset(groups[name] for name in accepted)
            key = (
                *(shape, weight, item.stackable, max_load),
                *(group, only_in, stop, priority),
                *(on_top, stacks.get(item.name), item.max_stack),
                int(Fraction(item.gap) / length),
            )
            same.setdefault(key, []).append(n)
        boxes = []
        for key, numbers in same.items():
            volume = prod(key[0][0])
            boxes.append(Box(key[0], volume, *key[1:], volume, tuple(numbers)))
        return tuple(boxes)

    fixed_boxes = join_equal([placement.item for placement in fixed])
    kinds = {n: kind for kind, box in enumerate(fixed_boxes) for n in box.items}
    fixed_left = enumerate(fixed)

    same_bins: dict[_Kind, list[int]] = {}
    for n, bin in enumerate(bins):
        max_weight = weigh(bin.max_weight)
        if bin.axles:  # they cannot hold more than both together
            free = sum(Fraction(a.max_load) - Fraction(a.empty_load) for a in bin.axles)
            on_axles = int(free / heaviness)
            max_weight = on_axles if max_weight is None else min(max_weight, on_axles)
        cost = int(Fraction(bin.cost) / price)
        refused = {group for group, home in homes.items() if home != n}
        inside = []
        for number, placement in islice(fixed_left, len(bin.fixed)):
            kind = kinds[number] - len(fixed_boxes)
            position, size = to_units(placement.position), to_units(placement.size)
            inside.append(Placed(kind, *position, *size))
            box = fixed_boxes[kind]
            if max_weight is not None:
                max_weight -= box.weight
            if box.group is not None:
                refused |= rivals[box.group]
        inside.sort(key=lambda placed: (placed.y, placed))
        shelves = [
            (*to_units((s.height, s.thickness, Decimal(0)))[:2], weigh(s.max_weight))
            for s in bin.shelves
        ]
        zones = [
            Placed(0, *to_units(zone.position), *to_units(zone.size)).region
            for zone in bin.blocked
        ]
        limits = _find_limits(bin, inside, fixed_boxes, length, heaviness)
        key = _Kind(
            to_units(bin.size),
            max_weight,
            cost,
            tuple(inside),
            tuple(sorted(shelves, key=lambda shelf: shelf[0])),
            tuple(sorted(zones)),
            bin.name if bin.name in needed else None,
            frozenset(refused),
            bin.door,
            (Fraction(bin.width) / length, Fraction(bin.depth) / length)
            if limits
            else (Fraction(0), Fraction(0)),
            limits,
        )
        same_bins.setdefault(key, []).append(n)

    boxes = list(join_equal(items))
    gaps = sorted({box.gap for box in boxes})
    containers = [
        _make_container(kind, fixed_boxes, numbers, gaps)
        for kind, numbers in same_bins.items()
    ]
    boxes = [box for box in boxes if any(holds(c, box) for c in containers)]
    for name in together:
        members = sum(item.group == name for item in items)
        group = [box for box in boxes if box.group == groups[name]]
        if sum(box.count for box in group) < members or not any(
            _can_hold_all(container, group) for container in containers
        ):
            boxes = [box for box in boxes if box.group != groups[name]]
    containers = [c for c in containers if any(holds(c, box) for box in boxes)]
    available = sum(container.count for container in containers)

    volumes = [0] * len(priorities)
    for box in boxes:
        volumes[box.priority] += box.volume * box.count
    units = [prod(most + 1 for most in volumes[n + 1 :]) for n in range(len(volumes))]
    boxes = [replace(box, worth=box.volume * units[box.priority]) for box in boxes]

    return Problem(
        boxes=tuple(boxes),
        fixed_boxes=fixed_boxes,
        containers=tuple(containers),
        rivals=tuple(rivals),
        together=frozenset(groups[name] for name in together),
        max_containers=min(available, 1) if goal is Goal.FILL_BIN else available,
        min_support=min_support,
        length_unit=length,
        cost_unit=price,
        priorities=tuple(volumes),
    )


def _can_hold_all(container: Container, boxes: Sequence[Box]) -> bool:
    """Tell if some boxes could go together in a container. It can be wrong if True."""
    weight = sum(box.weight * box.count for box in boxes)
    return (
        all(holds(container, box) for box in boxes)
        and sum(box.volume * box.count for box in boxes) <= container.volume
        and (container.max_weight is None or weight <= container.max_weight)
    )


def _make_container(
    kind: _Kind,
    fixed_boxes: Sequence[Box],
    bins: Sequence[int],
    gaps: Sequence[int],
) -> Container:
    width, height, depth = kind.size
    levels = []
    taken = [placed.region for placed in kind.fixed]
    asked: list[int | None] = [fixed_boxes[placed.box].gap for placed in kind.fixed]
    floor, limit = 0, None
    for start, thickness, max_weight in kind.shelves:
        levels.append(Level(floor, start, limit))
        floor, limit = start + thickness, max_weight
        taken.append((0, start, 0, width, floor, depth))
        asked.append(None)  # nothing can be beside it
    levels.append(Level(floor, height, limit))

    for placed in kind.fixed:
        weight = fixed_boxes[placed.box].weight
        levels = [
            level._replace(max_weight=level.max_weight - weight)
            if level.max_weight is not None and level.floor <= placed.y < level.ceiling
            else level
            for level in levels
        ]

    # Nothing new can go behind a fixed box, so that room is like a blocked zone. But it
    # is only the way to the door, so it can be as near as it is.
    shadows = [
        get_shadow(kind.door, placed.region, kind.size)
        for placed in kind.fixed
        if kind.door is not None
    ]
    for n, zone in enumerate((*kind.zones, *shadows)):
        parts = [zone]
        for region in taken:
            parts = [left for part in parts for left in subtract(part, region)]
        taken += parts
        asked += [0 if n < len(kind.zones) else None] * len(parts)

    volume = prod(kind.size)
    for x1, y1, z1, x2, y2, z2 in taken:
        volume -= (x2 - x1) * (y2 - y1) * (z2 - z1)

    return Container(
        size=kind.size,
        volume=volume,
        max_weight=kind.max_weight,
        cost=kind.cost,
        name=kind.name,
        refused=kind.refused,
        bins=tuple(bins),
        fixed=kind.fixed,
        levels=tuple(levels),
        taken=tuple(taken),
        gaps=tuple(asked),
        spaces={gap: _find_spaces(kind.size, taken, asked, gap) for gap in gaps},
        door=kind.door,
        room=kind.room,
        limits=kind.limits,
    )


def _find_spaces(
    size: Size, taken: Sequence[Space], asked: Sequence[int | None], gap: int
) -> tuple[Space, ...]:
    """Return the largest places for a box with a gap in a container."""
    width, height, depth = size
    if min(width, depth) <= 2 * gap:
        return ()
    spaces: list[Space] = [(gap, 0, gap, width - gap, height, depth - gap)]
    for region, other in zip(taken, asked, strict=True):
        distance = get_distance(gap, other)
        spaces = cut(spaces, widen(region, distance) if distance else region)
    return tuple(spaces)


def _find_limits(
    bin: Bin,
    fixed: Sequence[Placed],
    fixed_boxes: Sequence[Box],
    length: Fraction,
    heaviness: Fraction,
) -> tuple[Limit, ...]:
    """Return the limits on where the weight of a bin is, in whole numbers."""
    weights = [fixed_boxes[p.box].weight for p in fixed]
    limits = []

    def add(
        axis: int,
        slope: Fraction,
        constant: Fraction,
        most: Fraction,
        every_stop: bool = False,
    ) -> None:
        centers = [2 * p[1 + axis] + p[4 + axis] for p in fixed]
        moment = sum(w * c for w, c in zip(weights, centers, strict=True))
        most -= slope * moment + constant * sum(weights)
        common = lcm(slope.denominator, constant.denominator, most.denominator)
        limits.append(
            Limit(
                axis,
                int(slope * common),
                int(constant * common),
                int(most * common),
                every_stop,
            )
        )

    if bin.balance is not None:
        zero, one = Fraction(0), Fraction(1)
        sides = ((0, bin.balance.width, bin.width), (2, bin.balance.depth, bin.depth))
        for axis, limit, side in sides:
            if limit is not None:
                low, high = (2 * Fraction(n) * Fraction(side) / length for n in limit)
                add(axis, -one, low, zero)
                add(axis, one, -high, zero)
    for axle, other in zip(bin.axles, bin.axles[::-1], strict=True):
        # A box of weight w and center c puts w * (far - c) / (far - near) on an axle.
        near, far = (Fraction(a.position) / length for a in (axle, other))
        slope, constant = Fraction(-1, 2) / (far - near), far / (far - near)
        empty = Fraction(axle.empty_load) / heaviness
        most = Fraction(axle.max_load) / heaviness
        add(2, slope, constant, most - empty, every_stop=True)
        add(2, -slope, -constant, empty, every_stop=True)
    return tuple(limits)


def count_placed(plan: Plan) -> Counter[int]:
    """Return how many boxes of each kind are in a plan."""
    return Counter(placed.box for load in plan for placed in load.placed)
