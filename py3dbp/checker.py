"""An independent proof that a result is correct.

It shares no code with the search, so a bug there cannot hide itself. All the numbers
are exact and there is no tolerance.
"""

from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Collection, Iterable, Iterator, Sequence
from decimal import Decimal
from fractions import Fraction
from math import lcm

from .models import Bin, Door, Goal, Placement, Space
from .result import BinChoice, PackedBin, PackingResult

# In whole numbers: the lowest corner, then the opposite one.
Region = tuple[int, int, int, int, int, int]

# For each item, the ones that its base touches and the area they share.
Contacts = list[list[tuple[int, int]]]

AXES = ("width", "height", "depth")


def find_problems(result: PackingResult) -> list[str]:
    """Return readable problems. An empty list means that the result is correct."""
    problems = []
    for number, packed in enumerate(result.bins, 1):
        for problem in find_bin_problems(packed, result.min_support):
            problems.append(f"bin {number} ({packed.bin.name}): {problem}")

        for problem in _check_apart(packed, result.apart):
            problems.append(f"bin {number} ({packed.bin.name}): {problem}")
    problems += _check_together(result)

    # Equal items are interchangeable, so what matters is how many there are.
    given = Counter(result.items)
    found = Counter(p.item for packed in result.bins for p in packed.placements)
    found.update(result.unplaced)
    for item in given | found:
        if given[item] != found[item]:
            problems.append(
                f"item {item.name}: {given[item]} given, "
                f"but {found[item]} in the result"
            )

    available = Counter(result.given_bins)
    for bin, used in Counter(packed.bin for packed in result.bins).items():
        if used > available[bin]:
            problems.append(f"bin {bin.name}: {available[bin]} given, but {used} used")

    if result.goal is Goal.FILL_BIN and len(result.bins) > 1:
        problems.append(f"the goal is to fill one bin, but {len(result.bins)} are used")

    # A result that beats its own bounds shows that what it says was proved is false.
    if result.cost < result.cost_bound:
        problems.append(f"it costs less than its bound of {result.cost_bound:f}")
    if result.placed_volume > result.volume_bound:
        problems.append(
            f"it places more volume than its bound of {result.volume_bound:f}"
        )
    problems += _check_priorities(result)

    return problems


def _check_priorities(result: PackingResult) -> Iterator[str]:
    """Yield the priorities with more volume than their bound."""
    given = {item.priority for item in result.items}
    priorities: list[int | None] = [*sorted(given - {None})]  # type: ignore[type-var]
    if None in given:
        priorities.append(None)
    bounds = result.priority_bounds
    if len(bounds) != len(priorities) and (bounds or len(priorities) > 1):
        yield f"it has {len(bounds)} priority bounds for {len(priorities)} priorities"
        return
    for priority, bound in zip(priorities, bounds, strict=False):
        placed = sum(
            Fraction(p.item.volume)
            for packed in result.bins
            for p in packed.placements
            if p.item.priority == priority
        )
        if placed > Fraction(bound):
            which = (
                "without priority" if priority is None else f"of priority {priority}"
            )
            yield f"it places more volume {which} than its bound of {bound:f}"


def find_bin_problems(
    packed_bin: PackedBin, min_support: Decimal | float | str = 0
) -> list[str]:
    """Return the readable problems of one bin, or an empty list."""
    if not packed_bin.placements:
        return ["it is used, but it has no items"]

    bin = packed_bin.bin
    return _find_problems(bin, packed_bin.placements, Fraction(str(min_support)))


def find_choice_problems(choice: BinChoice) -> list[str]:
    """Return the readable problems of a choice of sizes, or an empty list."""
    problems = []
    if len(choice.bins) > choice.sizes:
        problems.append(f"{choice.sizes} sizes asked for, but {len(choice.bins)} given")
    for bin, times in Counter(choice.bins).items():
        if times > 1:
            problems.append(f"bin {bin.name}: it is {times} times in the choice")
        if bin not in choice.candidates:
            problems.append(f"bin {bin.name}: it is not one of the candidates")

    chosen = set(choice.bins)
    used = set()
    if len(choice.results) != len(choice.orders):
        problems.append(
            f"{len(choice.orders)} orders given, but {len(choice.results)} results"
        )
    for n, (order, result) in enumerate(
        zip(choice.orders, choice.results, strict=False)
    ):
        found = find_problems(result)
        if Counter(order) != Counter(result.items):
            found.append("its result is for other items")
        for bin in dict.fromkeys(packed.bin for packed in result.bins):
            if bin not in chosen:
                found.append(f"bin {bin.name}: it was not chosen")
        if not result.unplaced:
            used |= {packed.bin for packed in result.bins}
        problems += [f"order {n}: {problem}" for problem in found]

    for bin in choice.bins:
        if bin not in used:
            problems.append(f"bin {bin.name}: no complete order needs it")
    return problems


def find_empty_bin_problems(bin: Bin) -> list[str]:
    """Return the readable problems of a bin before anything new goes in."""
    return _find_problems(bin, (), Fraction(0))


def _find_problems(bin: Bin, new: Sequence[Placement], support: Fraction) -> list[str]:
    placements = (*bin.fixed, *new)
    size, regions, shelves, zones = _measure(bin, placements)
    floors = {0, *(region[4] for region in shelves)}
    contacts: Contacts = []
    has_limits = any(p.item.max_weight_on_top is not None for p in placements)
    if support > 0 or has_limits or bin.door is not None:
        contacts = _find_contacts(regions, floors)

    first_new = len(bin.fixed)  # the fixed ones do not need support
    return [
        *([] if new else _check_empty_bin(bin, size, shelves, zones)),
        *_check_names(bin, new),
        *_check_rotations(placements),
        *_check_bounds(placements, regions, size),
        *_check_overlaps(placements, regions),
        *_check_taken(bin, placements, regions, shelves, zones),
        *_check_gaps(bin, placements, size, regions, zones),
        *_check_weight(bin, placements, "items" if new else "fixed items"),
        *_check_shelves(bin, placements, regions, shelves),
        *_check_support(
            new, regions[first_new:], contacts[first_new:], support, floors
        ),
        *_check_stackable(placements, regions, shelves),
        *_check_only_on_top(placements, regions, shelves),
        *_check_stacks(placements, regions, shelves),
        *_check_weight_on_top(placements, regions, contacts),
        *_check_ways(bin, placements, regions, size),
        *_check_turns(bin, placements, contacts),
        *(find_balance_problems(bin, new) if new else []),
    ]


def find_balance_problems(bin: Bin, new: Sequence[Placement]) -> list[str]:
    """Return the readable problems of where the weight of a full bin is."""
    placements = (*bin.fixed, *new)
    return [*_check_center(bin, placements), *_check_axles(bin, placements)]


def _check_center(bin: Bin, placements: Sequence[Placement]) -> Iterator[str]:
    """Look for a center of gravity that is out of its limits."""
    total = sum(Fraction(p.item.weight) for p in placements)
    if bin.balance is None or not total:
        return
    for name, axis, limits in (
        ("width", 0, bin.balance.width),
        ("depth", 2, bin.balance.depth),
    ):
        if limits is None:
            continue
        # The mean of the centers, as a part of the side of the bin.
        center = sum(
            Fraction(p.item.weight) * (Fraction(p.position[axis]) * 2 + Fraction(side))
            for p in placements
            for side in (p.size[axis],)
        ) / (2 * total * Fraction(bin.size[axis]))
        if not Fraction(limits[0]) <= center <= Fraction(limits[1]):
            yield (
                f"its center of gravity is at {float(center):.4g} of the {name}, "
                f"out of the limits of {limits[0]:f} and {limits[1]:f}"
            )


def _check_axles(bin: Bin, placements: Sequence[Placement]) -> Iterator[str]:
    """Look for an axle with too much, or in the air, when leaving and at each stop."""
    if not bin.axles:
        return
    first, second = bin.axles
    distance = Fraction(second.position) - Fraction(first.position)
    stops = {p.item.stop for p in placements if p.item.stop is not None}
    for after in (0, *sorted(stops)):
        # The torque around the first axle gives what the second one holds.
        weight = torque = Fraction(0)
        for p in placements:
            if p.item.stop is None or p.item.stop > after:
                heavy = Fraction(p.item.weight)
                weight += heavy
                torque += heavy * (Fraction(p.position[2]) - Fraction(first.position))
                torque += heavy * Fraction(p.size[2]) / 2
        on_second = torque / distance
        when = f"after stop {after}, " if after else ""
        for axle, held in ((first, weight - on_second), (second, on_second)):
            load = held + Fraction(axle.empty_load)
            name = f"the axle at {axle.position:f}"
            if load > Fraction(axle.max_load):
                yield (
                    f"{when}{name} holds {float(load):.6g}, more than its limit "
                    f"of {axle.max_load:f}"
                )
            elif load < 0:
                yield f"{when}{name} is in the air: it would hold {float(load):.6g}"


def _check_apart(packed: PackedBin, apart: Iterable[tuple[str, str]]) -> Iterator[str]:
    """Look for groups that share the bin. Two fixed items can: the user knows why."""
    new = Counter(p.item.group for p in packed.placements)
    fixed = Counter(p.item.group for p in packed.bin.fixed)
    for one, other in apart:
        if one == other:
            total = new[one] + fixed[one]
            if new[one] and total > 1:
                yield f"it has {total} items of {one!r}, which go apart"
        elif (new[one] and new[other] + fixed[other]) or (new[other] and fixed[one]):
            yield f"it has items of {one!r} and {other!r}, which go apart"


def _check_together(result: PackingResult) -> Iterator[str]:
    for group in result.together:
        places = {
            n
            for n, packed in enumerate(result.bins)
            for p in packed.placements
            if p.item.group == group
        }
        # The bins are not used only because of what is fixed in them.
        fixed = {
            bin
            for bin in result.given_bins
            if any(p.item.group == group for p in bin.fixed)
        }
        is_far = fixed and any(result.bins[n].bin not in fixed for n in places)
        is_missing = any(item.group == group for item in result.unplaced)
        if places and (len(places) > 1 or is_missing or is_far):
            yield f"the items of {group!r} are not all in the same bin"


def _check_names(bin: Bin, placements: Sequence[Placement]) -> Iterator[str]:
    for placement in placements:
        names = placement.item.only_in
        if names is not None and bin.name not in names:
            yield f"{_describe(placement)} cannot go in this bin"


def _check_empty_bin(
    bin: Bin, size: Sequence[int], shelves: Sequence[Region], zones: Sequence[Region]
) -> Iterator[str]:
    for shelf, region in zip(bin.shelves, shelves, strict=True):
        if region[4] > size[1]:
            yield f"the shelf at {shelf.height:f} is out of the bin"
    for first, second in sorted(_find_pairs(shelves, shelves)):
        if first < second:
            yield (
                f"the shelf at {bin.shelves[second].height:f} overlaps "
                f"the one at {bin.shelves[first].height:f}"
            )
    for zone, region in zip(bin.blocked, zones, strict=True):
        if min(region) < 0 or any(region[n + 3] > size[n] for n in range(3)):
            yield f"the blocked zone at {_describe_position(zone)} is out of the bin"


def _check_taken(
    bin: Bin,
    placements: Sequence[Placement],
    regions: Sequence[Region],
    shelves: Sequence[Region],
    zones: Sequence[Region],
) -> Iterator[str]:
    """Look for items in the room of a shelf or of a blocked zone."""
    for n, m in sorted(_find_pairs(regions, shelves)):
        shelf = bin.shelves[m]
        yield f"{_describe(placements[n])} overlaps the shelf at {shelf.height:f}"
    for n, m in sorted(_find_pairs(regions, zones)):
        zone = _describe_position(bin.blocked[m])
        yield f"{_describe(placements[n])} is in the blocked zone at {zone}"


def _check_gaps(
    bin: Bin,
    placements: Sequence[Placement],
    size: Sequence[int],
    regions: Sequence[Region],
    zones: Sequence[Region],
) -> Iterator[str]:
    """Look for new items that are too close to a wall, a blocked zone or another item.

    What is already fixed in the bin can be as close as it is.
    """
    first_new = len(bin.fixed)
    if first_new == len(placements) or not any(p.item.gap for p in placements):
        return

    # In a smaller unit, where the gaps are whole numbers too.
    gaps, scale = _scale_gaps(bin, placements, size)
    regions = [_multiply(region, scale) for region in regions]
    zones = [_multiply(zone, scale) for zone in zones]
    wide = [
        (x1 - gap, y1, z1 - gap, x2 + gap, y2, z2 + gap)
        for (x1, y1, z1, x2, y2, z2), gap in zip(regions, gaps, strict=True)
    ]

    for n in range(first_new, len(placements)):
        near = [
            AXES[axis]
            for axis in (0, 2)
            if regions[n][axis] >= 0 and regions[n][axis + 3] <= size[axis] * scale
            if wide[n][axis] < 0 or wide[n][axis + 3] > size[axis] * scale
        ]
        if near:
            yield (
                f"{_describe(placements[n])} is closer than its gap of "
                f"{placements[n].item.gap:f} to a wall, in {', '.join(near)}"
            )

    # What overlaps is already reported.
    for n, m in sorted({*_find_pairs(wide, zones)} - {*_find_pairs(regions, zones)}):
        if n >= first_new:
            yield (
                f"{_describe(placements[n])} is closer than its gap of "
                f"{placements[n].item.gap:f} to the blocked zone at "
                f"{_describe_position(bin.blocked[m])}"
            )
    close = {(min(n, m), max(n, m)) for n, m in _find_pairs(wide, regions) if n != m}
    for n, m in sorted(close - {*_find_pairs(regions, regions)}):
        if m >= first_new:  # the fixed ones are the first
            one, other = placements[n], placements[m]
            needed = max(one.item.gap, other.item.gap)
            yield (
                f"{_describe(one)} and {_describe(other)} are closer than {needed:f}"
            )


def _scale_gaps(
    bin: Bin, placements: Sequence[Placement], size: Sequence[int]
) -> tuple[list[int], int]:
    """Return the gaps in whole numbers, and by how much to multiply the regions."""
    unit = Fraction(bin.width) / size[0]
    gaps = [Fraction(p.item.gap) / unit for p in placements]
    scale = lcm(*{gap.denominator for gap in gaps})
    return [int(gap * scale) for gap in gaps], scale


def _multiply(region: Region, scale: int) -> Region:
    x1, y1, z1, x2, y2, z2 = region
    return x1 * scale, y1 * scale, z1 * scale, x2 * scale, y2 * scale, z2 * scale


def _check_shelves(
    bin: Bin,
    placements: Sequence[Placement],
    regions: Sequence[Region],
    shelves: Sequence[Region],
) -> Iterator[str]:
    """Look for shelves with too much weight, until the next one."""
    for shelf, region in zip(bin.shelves, shelves, strict=True):
        if shelf.max_weight is None:
            continue
        top = region[4]
        higher = [other[1] for other in shelves if other[1] >= top]
        weight = sum(
            Fraction(placement.item.weight)
            for placement, (_, y, *_) in zip(placements, regions, strict=True)
            if y >= top and (not higher or y < min(higher))
        )
        if weight > Fraction(shelf.max_weight):
            yield (
                f"the shelf at {shelf.height:f} holds more weight than its limit "
                f"of {shelf.max_weight:f}"
            )


def _check_rotations(placements: Sequence[Placement]) -> Iterator[str]:
    for placement in placements:
        if placement.rotation not in placement.item.rotations:
            name = placement.rotation.name
            yield f"{_describe(placement)} has a rotation that is not allowed: {name}"


def _check_bounds(
    placements: Sequence[Placement], regions: Sequence[Region], size: Sequence[int]
) -> Iterator[str]:
    for placement, region in zip(placements, regions, strict=True):
        out = [
            name
            for axis, name in enumerate(AXES)
            if region[axis] < 0 or region[axis + 3] > size[axis]
        ]
        if out:
            yield f"{_describe(placement)} is out of the bin in {', '.join(out)}"


def _check_overlaps(
    placements: Sequence[Placement], regions: Sequence[Region]
) -> Iterator[str]:
    for first, second in sorted(_find_pairs(regions, regions)):
        if first < second:
            yield (
                f"{_describe(placements[first])} overlaps "
                f"{_describe(placements[second])}"
            )


def _check_weight(
    bin: Bin, placements: Sequence[Placement], what: str
) -> Iterator[str]:
    limit = bin.max_weight
    if limit is not None:
        *weights, most = _to_whole([*(p.item.weight for p in placements), limit])
        if sum(weights) > most:
            yield f"the {what} weigh more than the limit of {limit:f}"


def _check_support(
    placements: Sequence[Placement],
    regions: Sequence[Region],
    contacts: Contacts,
    support: Fraction,
    floors: Collection[int],
) -> Iterator[str]:
    if support <= 0:
        return

    for placement, region, below in zip(placements, regions, contacts, strict=True):
        x1, y1, z1, x2, _, z2 = region
        if y1 not in floors:
            held = sum(area for _, area in below)
            if held < support * ((x2 - x1) * (z2 - z1)):
                yield f"{_describe(placement)} has less support than {float(support)}"


def _check_stackable(
    placements: Sequence[Placement],
    regions: Sequence[Region],
    shelves: Sequence[Region],
) -> Iterator[str]:
    fragile = [n for n, p in enumerate(placements) if not p.item.stackable]
    for lower, upper in _find_above(fragile, regions, shelves):
        yield (
            f"{_describe(placements[upper])} is above "
            f"{_describe(placements[lower])}, which is not stackable"
        )


def _check_only_on_top(
    placements: Sequence[Placement],
    regions: Sequence[Region],
    shelves: Sequence[Region],
) -> Iterator[str]:
    """Look for items above one that does not accept their group."""
    strict = [n for n, p in enumerate(placements) if p.item.only_on_top is not None]
    for lower, upper in _find_above(strict, regions, shelves):
        groups = placements[lower].item.only_on_top or ()
        if placements[upper].item.group not in groups:
            yield (
                f"{_describe(placements[upper])} is above "
                f"{_describe(placements[lower])}, which accepts only "
                f"{' and '.join(map(repr, groups))} on top"
            )


def _check_stacks(
    placements: Sequence[Placement],
    regions: Sequence[Region],
    shelves: Sequence[Region],
) -> Iterator[str]:
    """Look for items in a stack that is higher than their limit."""
    limited = {p.item.name for p in placements if p.item.max_stack is not None}
    equal = [n for n, p in enumerate(placements) if p.item.name in limited]
    pairs = [
        (lower, upper)
        for lower, upper in _find_above(equal, regions, shelves)
        if placements[lower].item.name == placements[upper].item.name
    ]
    # How many there are at most under each one, and over each one.
    under, over = Counter[int](), Counter[int]()
    for lower, upper in sorted(pairs, key=lambda pair: regions[pair[1]][1]):
        under[upper] = max(under[upper], under[lower] + 1)
    for lower, upper in sorted(pairs, key=lambda pair: -regions[pair[0]][1]):
        over[lower] = max(over[lower], over[upper] + 1)
    for n in equal:
        limit = placements[n].item.max_stack
        total = under[n] + 1 + over[n]
        if limit is not None and total > limit:
            yield (
                f"{_describe(placements[n])} is in a stack of {total}, "
                f"more than its max_stack of {limit}"
            )


def _find_above(
    chosen: Sequence[int], regions: Sequence[Region], shelves: Sequence[Region]
) -> list[tuple[int, int]]:
    """Return each chosen item with each one that is above it, before the next shelf."""
    if not chosen:
        return []

    # All the room above each one, until the next shelf.
    highest = max(region[4] for region in regions) + 1
    above = []
    for n in chosen:
        x1, _, z1, x2, y2, z2 = regions[n]
        over = [shelf[1] for shelf in shelves if shelf[1] >= y2]
        ceiling = min(over, default=highest)
        above.append((x1, y2, z1, x2, ceiling, z2))

    # One that starts lower is not above: it overlaps, and that is reported.
    return [
        (chosen[lower], upper)
        for lower, upper in sorted(_find_pairs(above, regions))
        if regions[upper][1] >= above[lower][1]
    ]


def _check_weight_on_top(
    placements: Sequence[Placement], regions: Sequence[Region], contacts: Contacts
) -> Iterator[str]:
    limits = {
        n: Fraction(p.item.max_weight_on_top)
        for n, p in enumerate(placements)
        if p.item.max_weight_on_top is not None
    }
    if not limits:
        return

    # From top to bottom, so that each item already has everything it holds.
    loads = [Fraction(0)] * len(placements)
    for n in sorted(range(len(placements)), key=lambda n: -regions[n][1]):
        total = sum(area for _, area in contacts[n])
        weight = loads[n] + Fraction(placements[n].item.weight)
        if total and weight:
            for below, area in contacts[n]:
                loads[below] += weight * area / total

    for n, limit in limits.items():
        if loads[n] > limit:
            yield (
                f"{_describe(placements[n])} holds more weight than its limit "
                f"of {placements[n].item.max_weight_on_top:f}"
            )


def _check_ways(
    bin: Bin,
    placements: Sequence[Placement],
    regions: Sequence[Region],
    size: Sequence[int],
) -> Iterator[str]:
    """Load the new items in order, and look for one that cannot get to its place."""
    if bin.door is None:
        return

    # The room between each item and the door, as wide and as high as the item.
    movers = []
    ways: list[Region] = []
    for n in range(len(bin.fixed), len(placements)):
        x1, y1, z1, x2, y2, z2 = regions[n]
        if bin.door is Door.FRONT:
            way = x1, y1, z2, x2, y2, size[2]
        elif bin.door is Door.RIGHT:
            way = x2, y1, z1, size[0], y2, z2
        else:
            way = 0, y1, z1, x1, y2, z2
        if way[0] < way[3] and way[2] < way[5]:  # it is not next to the door
            movers.append(n)
            ways.append(way)

    for number, other in sorted(_find_pairs(ways, regions)):
        n = movers[number]
        if other < n:  # the fixed ones are the first, so they are always in
            yield (
                f"{_describe(placements[n])} cannot go in: "
                f"{_describe(placements[other])} is in its way"
            )


def _check_turns(
    bin: Bin, placements: Sequence[Placement], contacts: Contacts
) -> Iterator[str]:
    """Look for new items that go in before one under them, or of a later stop."""
    if bin.door is None:
        return

    first: tuple[int, Placement] | None = None  # the lowest stop until now
    for n in range(len(bin.fixed), len(placements)):
        placement = placements[n]
        for under, _ in contacts[n]:
            if under > n:
                yield (
                    f"{_describe(placement)} goes in before "
                    f"{_describe(placements[under])}, which is under it"
                )
        stop = placement.item.stop
        if stop is None:
            continue
        if first is not None and first[0] < stop:
            yield (
                f"{_describe(first[1])} of stop {first[0]} goes in before "
                f"{_describe(placement)} of stop {stop}"
            )
        if first is None or stop < first[0]:
            first = stop, placement


def _describe(placement: Placement) -> str:
    return f"{placement.item.name} at {_describe_position(placement)}"


def _describe_position(thing: Placement | Space) -> str:
    x, y, z = thing.position
    return f"({x:f}, {y:f}, {z:f})"


def _to_whole(numbers: Iterable[Decimal]) -> list[int]:
    """Return the numbers multiplied by their common denominator."""
    ratios = [number.as_integer_ratio() for number in numbers]
    common = lcm(*{bottom for _, bottom in ratios})
    return [top * (common // bottom) for top, bottom in ratios]


def _measure(
    bin: Bin, placements: Sequence[Placement]
) -> tuple[list[int], list[Region], list[Region], list[Region]]:
    """Return the size of the bin and the room of each item, shelf and blocked zone.

    All of them are in the same unit.
    """
    zero = Decimal(0)
    things = [(p.position, p.size) for p in placements]
    things += [
        ((zero, shelf.height, zero), (bin.width, shelf.thickness, bin.depth))
        for shelf in bin.shelves
    ]
    things += [(zone.position, zone.size) for zone in bin.blocked]
    whole = _to_whole(
        [*bin.size, *(n for pair in things for side in pair for n in side)]
    )

    regions = []
    for start in range(3, len(whole), 6):
        x, y, z, width, height, depth = whole[start : start + 6]
        regions.append((x, y, z, x + width, y + height, z + depth))
    items, shelves = len(placements), len(placements) + len(bin.shelves)
    return whole[:3], regions[:items], regions[items:shelves], regions[shelves:]


def _find_contacts(regions: Sequence[Region], floors: Collection[int]) -> Contacts:
    # Layers of one unit under each base and under each top. In whole numbers, they
    # only meet when the base and the top are at exactly the same height.
    bases = [(x1, y1 - 1, z1, x2, y1, z2) for x1, y1, z1, x2, _, z2 in regions]
    tops = [(x1, y2 - 1, z1, x2, y2, z2) for x1, _, z1, x2, y2, z2 in regions]

    contacts: Contacts = [[] for _ in regions]
    for upper, lower in _find_pairs(bases, tops):
        a, b = regions[upper], regions[lower]
        if a[1] not in floors:  # the floor holds everything that is on it
            width = min(a[3], b[3]) - max(a[0], b[0])
            depth = min(a[5], b[5]) - max(a[2], b[2])
            contacts[upper].append((lower, width * depth))
    return contacts


def _find_pairs(
    first: Sequence[Region], second: Sequence[Region]
) -> Iterator[tuple[int, int]]:
    """Find which regions of the first list share some room with one of the second.

    It goes along one axis and only compares the regions that are there at the same
    time. Touching is not sharing.
    """
    sweep = min(range(3), key=lambda axis: _count_pairs(first, second, axis))
    a, b = (axis for axis in range(3) if axis != sweep)

    entries = [(region[sweep], 0, n, region) for n, region in enumerate(first)]
    entries += [(region[sweep], 1, n, region) for n, region in enumerate(second)]
    entries.sort()

    active: tuple[list[tuple[int, Region]], list[tuple[int, Region]]] = ([], [])
    for start, side, n, region in entries:
        others = [other for other in active[1 - side] if other[1][sweep + 3] > start]
        active[1 - side][:] = others
        a1, a2, b1, b2 = region[a], region[a + 3], region[b], region[b + 3]
        for m, other in others:
            if other[a] < a2 and other[b] < b2 and other[a + 3] > a1:
                if other[b + 3] > b1:
                    yield (m, n) if side else (n, m)
        active[side].append((n, region))


def _count_pairs(first: Sequence[Region], second: Sequence[Region], axis: int) -> int:
    """Count the pairs that share some room along one axis."""
    starts = sorted(region[axis] for region in second)
    ends = sorted(region[axis + 3] for region in second)
    return sum(
        bisect_left(starts, region[axis + 3]) - bisect_right(ends, region[axis])
        for region in first
    )
