"""The problem in whole numbers, and the plans that answer it.

Whole numbers are exact and fast. All sizes share one unit, the largest that measures
every item and where the fixed ones start and end. Items can always be pushed against
each other or against a fixed one, so a bin loses nothing by being measured in that
unit, rounded down. The physical rules are the exception: a
position between two units can share the weight better. The search does not look at
those, and it never says that they are impossible: the bounds and the exhaustive search
prove things without the physical rules.

The axes are (width, height, depth) and the height is vertical.
"""

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from itertools import islice
from math import gcd, lcm, prod
from typing import NamedTuple

from .._spaces import Space, cut
from ..models import Bin, Goal, Item

Size = tuple[int, int, int]


@dataclass(frozen=True, slots=True)
class Box:
    """Items that are the same for the search. The first box is number 0."""

    sizes: tuple[Size, ...]  # one per different rotation
    volume: int
    weight: int
    stackable: bool
    max_load: Fraction | None  # in the unit of weight
    items: tuple[int, ...]  # where they are in the list of the caller

    @property
    def count(self) -> int:
        return len(self.items)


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


@dataclass(frozen=True, slots=True)
class Container:
    """Bins that are the same for the search."""

    size: Size
    volume: int  # without the fixed boxes
    max_weight: int | None  # that can still go in
    cost: int
    bins: tuple[int, ...]  # where they are in the list of the caller
    fixed: tuple[Placed, ...]  # already in, the lowest first
    spaces: tuple[Space, ...]  # the largest empty ones, as in py3dbp._spaces

    @property
    def count(self) -> int:
        return len(self.bins)


class Load(NamedTuple):
    """One used bin."""

    container: int
    placed: tuple[Placed, ...]


Plan = tuple[Load, ...]


class Score(NamedTuple):
    """How good a plan is. Lower is better, and the first field decides first."""

    unplaced_volume: int
    cost: int
    container_volume: int  # only to choose among plans with the same cost


@dataclass(frozen=True, slots=True)
class Problem:
    """Items that fit in no bin and bins that hold no item are already out."""

    boxes: tuple[Box, ...]
    fixed_boxes: tuple[Box, ...]  # with negative numbers, to count from the end
    containers: tuple[Container, ...]
    max_containers: int  # how many a plan can use, at most
    min_support: Fraction
    length_unit: Fraction
    cost_unit: Fraction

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
            not box.stackable or box.max_load is not None for box in self.all_boxes
        )

    def score(self, plan: Plan) -> Score:
        used = [self.containers[load.container] for load in plan]
        placed = sum(self.boxes[p.box].volume for load in plan for p in load.placed)
        return Score(
            self.volume - placed,
            sum(container.cost for container in used),
            sum(container.volume for container in used),
        )


def holds(container: Container, box: Box) -> bool:
    """Tell if a box fits in a container when it is alone."""
    if container.max_weight is not None and box.weight > container.max_weight:
        return False
    return any(
        width <= x2 - x1 and height <= y2 - y1 and depth <= z2 - z1
        for width, height, depth in box.sizes
        for x1, y1, z1, x2, y2, z2 in container.spaces
    )


def _get_unit(values: Iterable[Fraction]) -> Fraction:
    """Return the largest number that divides all the others exactly."""
    known = [value for value in values if value]
    if not known:
        return Fraction(1)
    denominator = lcm(*(value.denominator for value in known))
    return Fraction(gcd(*(int(value * denominator) for value in known)), denominator)


def make_problem(
    items: Sequence[Item],
    bins: Sequence[Bin],
    goal: Goal = Goal.FEWEST_BINS,
    min_support: Fraction = Fraction(0),
) -> Problem:
    fixed = [placement for bin in bins for placement in bin.fixed]
    everything = [*items, *(placement.item for placement in fixed)]
    lengths = [side for item in everything for side in item.size]
    lengths += [side for placement in fixed for side in placement.position]
    length = _get_unit(Fraction(side) for side in lengths)
    heaviness = _get_unit(Fraction(item.weight) for item in everything)
    price = _get_unit(Fraction(bin.cost) for bin in bins)

    def to_units(size: tuple[Decimal, Decimal, Decimal]) -> Size:
        width, height, depth = (int(Fraction(side) / length) for side in size)
        return width, height, depth

    def join_equal(items: Sequence[Item]) -> tuple[Box, ...]:
        same: dict[tuple[tuple[Size, ...], int, bool, Fraction | None], list[int]] = {}
        for n, item in enumerate(items):
            sizes = {to_units(rotation.apply(item.size)) for rotation in item.rotations}
            weight = int(Fraction(item.weight) / heaviness)
            limit = item.max_weight_on_top
            max_load = None if limit is None else Fraction(limit) / heaviness
            key = (tuple(sorted(sizes)), weight, item.stackable, max_load)
            same.setdefault(key, []).append(n)
        return tuple(
            Box(sizes, prod(sizes[0]), weight, stackable, max_load, tuple(numbers))
            for (sizes, weight, stackable, max_load), numbers in same.items()
        )

    fixed_boxes = join_equal([placement.item for placement in fixed])
    kinds = {n: kind for kind, box in enumerate(fixed_boxes) for n in box.items}
    fixed_left = enumerate(fixed)

    same_bins: dict[tuple[Size, int | None, int, tuple[Placed, ...]], list[int]] = {}
    for n, bin in enumerate(bins):
        limit = bin.max_weight
        max_weight = None if limit is None else int(Fraction(limit) / heaviness)
        cost = int(Fraction(bin.cost) / price)
        inside = []
        for number, placement in islice(fixed_left, len(bin.fixed)):
            kind = kinds[number] - len(fixed_boxes)
            position, size = to_units(placement.position), to_units(placement.size)
            inside.append(Placed(kind, *position, *size))
            if max_weight is not None:
                max_weight -= fixed_boxes[kind].weight
        inside.sort(key=lambda placed: (placed.y, placed))
        key = to_units(bin.size), max_weight, cost, tuple(inside)
        same_bins.setdefault(key, []).append(n)

    containers = [_make_container(*key, numbers) for key, numbers in same_bins.items()]
    boxes = [b for b in join_equal(items) if any(holds(c, b) for c in containers)]
    containers = [c for c in containers if any(holds(c, box) for box in boxes)]
    available = sum(container.count for container in containers)

    return Problem(
        boxes=tuple(boxes),
        fixed_boxes=fixed_boxes,
        containers=tuple(containers),
        max_containers=min(available, 1) if goal is Goal.FILL_BIN else available,
        min_support=min_support,
        length_unit=length,
        cost_unit=price,
    )


def _make_container(
    size: Size,
    max_weight: int | None,
    cost: int,
    fixed: tuple[Placed, ...],
    bins: Sequence[int],
) -> Container:
    volume = prod(size)
    spaces: list[Space] = [(0, 0, 0, *size)]
    for placed in fixed:
        volume -= prod(placed.size)
        spaces = cut(spaces, placed.region)
    return Container(size, volume, max_weight, cost, tuple(bins), fixed, tuple(spaces))


def count_placed(plan: Plan) -> Counter[int]:
    """Return how many boxes of each kind are in a plan."""
    return Counter(placed.box for load in plan for placed in load.placed)
