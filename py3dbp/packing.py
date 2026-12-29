"""The entry point of the library."""

from collections.abc import Iterable
from decimal import Decimal
from fractions import Fraction

from ._numbers import Number, from_fraction, not_negative, positive
from ._search.problem import Placed, Plan, Problem, make_problem
from ._search.solver import solve
from .models import Bin, Goal, Item
from .result import PackedBin, PackingResult, Placement


class PackingError(Exception):
    """The library found a mistake in its own result. Please report it."""


def pack(
    items: Iterable[Item],
    bins: Iterable[Bin],
    *,
    goal: Goal = Goal.FEWEST_BINS,
    min_support: Number = 0,
    time_limit: float | None = None,
) -> PackingResult:
    """Pack the items into the bins.

    goal says what to look for: see Goal.

    min_support is the part of its base, from 0 to 1, that each item needs to have on
    the floor or on other items. With 0, items can float.

    time_limit is how many seconds to look for a better result, or for the proof that
    there is none. It stops before if it finds the proof. Without it, the answer is
    fast and always the same.

    Every result is checked before it is returned.
    """
    items, bins = tuple(items), tuple(bins)
    for given, kind in ((items, Item), (bins, Bin)):
        for thing in given:
            if not isinstance(thing, kind):
                raise TypeError(f"expected {kind.__name__} objects, got {thing!r}")

    goal = Goal(goal)
    support = not_negative("pack()", "min_support", min_support)
    if support > 1:
        raise ValueError(f"pack(): min_support cannot be over 1, got {min_support!r}")
    if time_limit is not None:
        time_limit = float(positive("pack()", "time_limit", time_limit))

    problem = make_problem(items, bins, goal, Fraction(support))
    plan, bounds = solve(problem, time_limit)

    packed, unplaced = _read_plan(problem, plan, items, bins)
    result = PackingResult(
        items=items,
        given_bins=bins,
        bins=packed,
        unplaced=unplaced,
        goal=goal,
        min_support=support,
        lower_bound=from_fraction(bounds.cost * problem.cost_unit),
        volume_bound=from_fraction(bounds.volume * problem.length_unit**3),
    )
    if problems := result.check():
        raise PackingError("; ".join(problems))

    return result


def _read_plan(
    problem: Problem, plan: Plan, items: tuple[Item, ...], bins: tuple[Bin, ...]
) -> tuple[tuple[PackedBin, ...], tuple[Item, ...]]:
    """Turn a plan in whole numbers into the items and bins of the caller."""
    items_left = [iter(box.items) for box in problem.boxes]
    bins_left = [iter(container.bins) for container in problem.containers]
    placed_items = set()
    packed = []

    for load in plan:
        placements = []
        for placed in sorted(load.placed, key=lambda p: (p.y, p.z, p.x)):  # bottom up
            n = next(items_left[placed.box])
            placed_items.add(n)
            placements.append(_read_placement(problem, items[n], placed))
        number = next(bins_left[load.container])
        packed.append((number, PackedBin(bins[number], tuple(placements))))

    packed.sort(key=lambda pair: pair[0])
    unplaced = (item for n, item in enumerate(items) if n not in placed_items)
    return tuple(packed_bin for _, packed_bin in packed), tuple(unplaced)


def _read_placement(problem: Problem, item: Item, placed: Placed) -> Placement:
    def to_decimal(length: int) -> Decimal:
        return from_fraction(length * problem.length_unit)

    size = to_decimal(placed.width), to_decimal(placed.height), to_decimal(placed.depth)
    position = to_decimal(placed.x), to_decimal(placed.y), to_decimal(placed.z)
    rotation = next(r for r in item.rotations if r.apply(item.size) == size)
    return Placement(item, position, rotation)
