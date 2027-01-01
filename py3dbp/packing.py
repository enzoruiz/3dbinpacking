"""The entry point of the library."""

from collections.abc import Iterable
from decimal import Decimal
from fractions import Fraction
from time import monotonic
from typing import NamedTuple

from ._numbers import Number, from_fraction, not_negative, positive
from ._search.bounds import get_volume_bounds
from ._search.doors import find_order, turn
from ._search.evening import even_out
from ._search.problem import Load, Placed, Plan, Problem, make_problem
from ._search.solver import solve
from .models import Bin, Goal, Item, Placement, read_texts
from .result import PackedBin, PackingResult

# With a time limit, how much of it is only to make the weights more even.
EVENING_PART = 0.2


class PackingError(Exception):
    """The library found a mistake in its own result. Please report it."""


def pack(
    items: Iterable[Item],
    bins: Iterable[Bin],
    *,
    goal: Goal = Goal.FEWEST_BINS,
    min_support: Number = 0,
    time_limit: float | None = None,
    apart: Iterable[tuple[str, str]] = (),
    together: Iterable[str] = (),
    even_weight: bool = False,
) -> PackingResult:
    """Pack the items into the bins.

    goal says what to look for: see Goal.

    min_support is the part of its base, from 0 to 1, that each item needs to have on
    the floor or on other items. With 0, items can float.

    apart has pairs of groups that never share a bin. The items of a group that is apart
    from itself, as in ("glass", "glass"), go in different bins.

    together has groups whose items go all in the same bin. If they do not fit, all of
    them are left out.

    When not everything fits, the items with the best priority go in first: see Item.

    With even_weight, the used bins weigh as much alike as it can make them, with the
    same bins, the same cost and the same items in them. It does not prove that nothing
    is more even.

    time_limit is how many seconds to look for a better result, or for the proof that
    there is none. It stops before if it finds the proof. Without it, the answer is
    fast and always the same.

    In a bin with a door, the placements are in the order to load them, and the same
    order from the end to the start is good to unload. The items have all a stop, or
    none of them has one.

    Every result is checked before it is returned.
    """
    items, bins = tuple(items), tuple(bins)
    for given, kind in ((items, Item), (bins, Bin)):
        for thing in given:
            if not isinstance(thing, kind):
                raise TypeError(f"expected {kind.__name__} objects, got {thing!r}")

    goal = Goal(goal)
    rules = read_rules("pack()", bins, min_support, apart, together)
    time_limit = read_time_limit("pack()", time_limit)
    check_stops("pack()", items, bins)

    result = pack_unchecked(
        items, bins, goal, rules, time_limit, even_weight=bool(even_weight)
    )
    if problems := result.check():
        raise PackingError("; ".join(problems))

    return result


class Rules(NamedTuple):
    """The options that are the same for all the bins."""

    min_support: Decimal
    apart: tuple[tuple[str, str], ...]
    together: tuple[str, ...]


def read_rules(
    owner: str,
    bins: tuple[Bin, ...],
    min_support: Number,
    apart: Iterable[tuple[str, str]],
    together: Iterable[str],
) -> Rules:
    support = not_negative(owner, "min_support", min_support)
    if support > 1:
        raise ValueError(f"{owner}: min_support cannot be over 1, got {min_support!r}")

    pairs = _read_pairs(owner, apart)
    groups = read_texts(owner, "together", together)
    _check_groups(owner, bins, pairs, groups)
    return Rules(support, pairs, groups)


def check_stops(owner: str, items: Iterable[Item], bins: Iterable[Bin]) -> None:
    """Raise an error when a stop is missing, or a door that the stops need."""
    have = {item.stop is not None: item.name for item in reversed(tuple(items))}
    if len(have) == 2:
        raise ValueError(f"{owner}: {have[True]} has a stop and {have[False]} does not")
    if True in have:
        for bin in bins:
            if bin.door is None:
                raise ValueError(
                    f"{owner}: the items have a stop, so {bin.name} needs a door"
                )


def read_time_limit(owner: str, time_limit: float | None) -> float | None:
    if time_limit is None:
        return None
    return float(positive(owner, "time_limit", time_limit))


def pack_unchecked(
    items: tuple[Item, ...],
    bins: tuple[Bin, ...],
    goal: Goal,
    rules: Rules,
    time_limit: float | None = None,
    effort: float = 1,
    deadline: float | None = None,
    even_weight: bool = False,
) -> PackingResult:
    """Do the work of pack() without the last check. See solve() for the effort."""
    support, pairs, groups = rules
    problem = make_problem(items, bins, goal, Fraction(support), pairs, groups)
    end = None if time_limit is None else monotonic() + time_limit
    if even_weight and time_limit is not None:
        time_limit *= 1 - EVENING_PART
    plan, bounds = solve(problem, time_limit, effort, deadline)
    if even_weight:
        plan = even_out(problem, plan, end)

    volume_bound, priority_bounds = get_volume_bounds(
        problem, problem.worth - problem.score(plan).unplaced_worth, bounds
    )
    volume_unit = problem.length_unit**3

    packed, unplaced = _read_plan(problem, plan, items, bins)
    return PackingResult(
        items=items,
        given_bins=bins,
        bins=packed,
        unplaced=unplaced,
        goal=goal,
        min_support=support,
        cost_bound=from_fraction(bounds.cost * problem.cost_unit),
        volume_bound=from_fraction(volume_bound * volume_unit),
        apart=pairs,
        together=groups,
        priority_bounds=tuple(from_fraction(n * volume_unit) for n in priority_bounds),
    )


def _read_pairs(
    owner: str, apart: Iterable[Iterable[str]]
) -> tuple[tuple[str, str], ...]:
    pairs = []
    for pair in apart:
        groups = read_texts(owner, "apart", pair)
        if len(groups) != 2:
            raise ValueError(
                f"{owner}: each pair of apart needs two groups, got {pair!r}"
            )
        pairs.append((groups[0], groups[1]))
    return tuple(pairs)


def _check_groups(
    owner: str,
    bins: tuple[Bin, ...],
    apart: tuple[tuple[str, str], ...],
    together: tuple[str, ...],
) -> None:
    for group in together:
        if (group, group) in apart:
            raise ValueError(
                f"{owner}: the group {group!r} cannot be together and apart from itself"
            )
        fixed = sum(any(p.item.group == group for p in bin.fixed) for bin in bins)
        if fixed > 1:
            raise ValueError(
                f"{owner}: the group {group!r} is fixed in {fixed} bins, "
                "so it cannot be together"
            )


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
        for placed in _sort(problem, load):
            n = next(items_left[placed.box])
            placed_items.add(n)
            placements.append(_read_placement(problem, items[n], placed))
        number = next(bins_left[load.container])
        packed.append((number, PackedBin(bins[number], tuple(placements))))

    packed.sort(key=lambda pair: pair[0])
    unplaced = (item for n, item in enumerate(items) if n not in placed_items)
    return tuple(packed_bin for _, packed_bin in packed), tuple(unplaced)


def _sort(problem: Problem, load: Load) -> list[Placed]:
    """Return the boxes from the bottom up, or in the order to load them with a door."""
    placed = sorted(load.final, key=lambda p: (p.y, p.z, p.x))
    door = problem.containers[load.container].door
    if door is None:
        return placed
    turned = [turn(door, box.region) for box in placed]
    order = find_order(turned, [problem.boxes[box.box].stop for box in placed])
    if order is None:
        raise PackingError("there is no order to load the items")
    return [placed[n] for n in order]


def _read_placement(problem: Problem, item: Item, placed: Placed) -> Placement:
    def to_decimal(length: int) -> Decimal:
        return from_fraction(length * problem.length_unit)

    size = to_decimal(placed.width), to_decimal(placed.height), to_decimal(placed.depth)
    position = to_decimal(placed.x), to_decimal(placed.y), to_decimal(placed.z)
    rotation = next(r for r in item.rotations if r.apply(item.size) == size)
    return Placement(item, position, rotation)
