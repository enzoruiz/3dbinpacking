"""The best result of tiny problems, trying everything. Slow and simple on purpose.

It shares no code with the search. Sizes, weights and costs must be whole numbers, and
boxes are drawn in unit cells, so there are no formulas to get wrong.
"""

from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from copy import copy
from decimal import Decimal
from fractions import Fraction
from functools import cache, lru_cache
from itertools import permutations, product
from random import Random
from typing import Any

from py3dbp.models import (
    UPRIGHT_ROTATIONS,
    Axle,
    Balance,
    Bin,
    Door,
    Goal,
    Item,
    Placement,
    Rotation,
    Shelf,
    Space,
)

Cell = tuple[int, int, int]
Cells = frozenset[Cell]


def make_random_case(
    rng: Random, with_rules: bool
) -> tuple[list[Item], list[Bin], Goal, Fraction]:
    """Return a tiny problem that can be solved by trying everything."""
    longest = 3 if with_rules else rng.choice((3, 4, 5))
    bins = []
    for n in range(rng.choice((1, 2, 2))):
        size = [rng.randint(2, longest) for _ in range(3)]
        if with_rules:
            size[rng.randrange(3)] = 2
        max_weight = rng.choice((None, None, rng.randint(1, 8)))
        bins.append(
            Bin(f"bin-{n}", *size, max_weight, cost=rng.choice((0, 1, 1, 2, 3)))
        )
    if len(bins) == 2 and rng.random() < 0.4:
        bins[1] = bins[0]

    items: list[Item] = []
    for n in range(rng.randint(1, 3 if with_rules else 5)):
        if items and rng.random() < 0.25:
            items.append(items[-1])
            continue
        items.append(
            Item(
                f"item-{n}",
                *(rng.randint(1, max(2, longest - 1)) for _ in range(3)),
                weight=rng.choice((0, 1, 2, 3)),
                rotations=rng.choice(
                    (tuple(Rotation), UPRIGHT_ROTATIONS, (Rotation.WHD,))
                ),
                stackable=not with_rules or rng.random() < 0.7,
                max_weight_on_top=rng.choice((None, 0, 1, 2)) if with_rules else None,
            )
        )
    goal = rng.choice((Goal.FEWEST_BINS, Goal.FEWEST_BINS, Goal.FILL_BIN))
    support = rng.choice((0, Fraction(1, 2), Fraction(3, 4), 1)) if with_rules else 0
    return items, bins, goal, Fraction(support)


def add_doors(
    rng: Random, items: Sequence[Item], bins: Sequence[Bin]
) -> tuple[list[Item], list[Bin]]:
    """Return the same with doors, and most of the times with stops."""
    has_stops = rng.random() < 0.75
    last = rng.choice((2, 2, 3))
    new_items = [
        replace_values(item, stop=rng.randint(1, last) if has_stops else None)
        for item in items
    ]
    doors = {bin: rng.choice(tuple(Door)) for bin in bins}
    if not has_stops and rng.random() < 0.2:
        doors[bins[0]] = None
    return new_items, [replace_values(bin, door=doors[bin]) for bin in bins]


def replace_values(thing: Item | Bin, **values: object) -> Item | Bin:
    new = copy(thing)
    for name, value in values.items():
        object.__setattr__(new, name, value)
    return new


def fill_a_bit(rng: Random, bin: Bin, with_rules: bool, with_shelves: bool) -> Bin:
    """Return the same bin with some things that are already inside, or without any."""

    def add(**things: object) -> Bin:
        options = {
            "cost": bin.cost,
            "fixed": bin.fixed,
            "shelves": bin.shelves,
            "blocked": bin.blocked,
        }
        try:
            return Bin(bin.name, *bin.size, bin.max_weight, **{**options, **things})
        except ValueError:  # it does not fit there
            return bin

    def choose_position() -> list[int]:
        return [rng.randint(0, int(side) - 1) for side in bin.size]

    if with_shelves:
        for _ in range(rng.choice((0, 1, 1, 2))):
            height = rng.randint(0, int(bin.height) - 1)
            shelf = Shelf(height, 1, rng.choice((None, None, 1, 3)))
            bin = add(shelves=[*bin.shelves, shelf])
        for _ in range(rng.choice((0, 0, 1, 2))):
            size = [rng.randint(1, 3) for _ in range(3)]
            bin = add(blocked=[*bin.blocked, Space(choose_position(), size)])

    for n in range(rng.randint(0, 1 if with_shelves else 3)):
        item = Item(
            f"fixed-{n}",
            *(rng.randint(1, 2) for _ in range(3)),
            weight=rng.choice((0, 0, 1, 2)),
            stackable=not with_rules or rng.random() < 0.8,
            max_weight_on_top=rng.choice((None, None, 1, 3)) if with_rules else None,
        )
        fixed = Placement(item, choose_position(), rng.choice(tuple(Rotation)))
        bin = add(fixed=[*bin.fixed, fixed])
    return bin


def add_stacks(
    rng: Random, items: Sequence[Item], bins: Sequence[Bin]
) -> tuple[list[Item], list[Bin]]:
    """Return the same with rules about what goes on top, also for what is fixed."""
    names = rng.choice(("a", "aab"))
    groups = rng.choice((("x",), ("x", "y"), ("x", "y", None)))
    lists = rng.choice(((None,), (None, ("x",)), (None, ("x",), ("y",), ("x", "y"))))
    limits = rng.choice(((None,), (1, 2), (None, 2, 3), (None, 1, 2, 3)))

    def change(item: Item) -> Item:
        return replace_values(
            item,
            name=rng.choice(names),
            group=rng.choice(groups),
            only_on_top=rng.choice(lists) if item.stackable else None,
            max_stack=rng.choice(limits),
        )

    # Some items are still equal.
    changed = {item: change(item) for item in items}
    new_items = [changed[i] if rng.random() < 0.5 else change(i) for i in items]
    new_bins = []
    for bin in bins:
        fixed = [Placement(change(p.item), p.position, p.rotation) for p in bin.fixed]
        new = replace_values(bin, fixed=tuple(fixed))
        new_bins.append(new if are_fixed_right(new) else bin)
    return new_items, new_bins


def are_fixed_right(bin: Bin) -> bool:
    """Tell if what is fixed in a bin follows the rules."""
    levels, limits = get_levels(bin)
    items = [placement.item for placement in bin.fixed]
    places = [get_cells(placement) for placement in bin.fixed]
    return follows_rules(items, places, Fraction(0), 0, levels, limits)


def get_levels(bin: Bin) -> tuple[list[int], list[Decimal | None]]:
    """Return the number of the shelf under each height, and what each shelf holds.

    The number is -1 inside a shelf.
    """
    shelves = sorted(bin.shelves, key=lambda shelf: shelf.height)
    levels = [0] * int(bin.height)
    for n, shelf in enumerate(shelves, 1):
        bottom, top = int(shelf.height), int(shelf.height + shelf.thickness)
        levels[bottom:top] = [-1] * (top - bottom)
        levels[top:] = [n] * (len(levels) - top)
    return levels, [shelf.max_weight for shelf in shelves]


def solve(
    items: Sequence[Item],
    bins: Sequence[Bin],
    goal: Goal = Goal.FEWEST_BINS,
    min_support: Fraction = Fraction(0),
    apart: Sequence[Sequence[str]] = (),
    together: Sequence[str] = (),
    measure: Callable[[list[Item]], Any] | None = None,
) -> dict[Any, int]:
    """Return the lowest cost for each volume that can be placed.

    measure can give something else to tell plans apart, from the placed items.
    """

    @cache
    def fits(numbers: tuple[int, ...], bin: Bin) -> bool:
        chosen = [items[n] for n in numbers]
        inside = [placement.item for placement in bin.fixed]
        taken = [get_cells(placement) for placement in bin.fixed]
        zones = [get_cells(zone) for zone in bin.blocked]
        levels, limits = get_levels(bin)
        for shelf in bin.shelves:
            bottom, top = int(shelf.height), int(shelf.height + shelf.thickness)
            zones.append(
                frozenset(
                    product(
                        range(int(bin.width)), range(bottom, top), range(int(bin.depth))
                    )
                )
            )
        size = int(bin.width), int(bin.height), int(bin.depth)
        everything = chosen + inside
        weight = sum(item.weight for item in everything)
        if bin.max_weight is not None and weight > bin.max_weight:
            return False
        if (
            min_support
            or bin.balance is not None
            or bin.axles
            or any(limit is not None for limit in limits)
            or any(
                not item.stackable
                or item.max_weight_on_top is not None
                or item.only_on_top is not None
                or item.max_stack is not None
                for item in everything
            )
        ):
            return any(
                follows_rules(
                    everything, places + taken, min_support, len(chosen), levels, limits
                )
                and (bin.door is None or can_load(chosen, places, bin, taken))
                and is_balanced(everything, places + taken, bin)
                and are_axles_right(everything, places + taken, bin)
                for places in try_all(chosen, size, taken + zones)
            )
        if bin.door is not None:
            return can_fill_by_the_door(chosen, bin, taken, zones)
        return can_fill(chosen, size, taken + zones)

    lowest: dict[Any, int] = {}
    # Each item goes to one of the bins, or stays out (None).
    for choice in product((None, *range(len(bins))), repeat=len(items)):
        used = set(choice) - {None}
        if goal is Goal.FILL_BIN and len(used) > 1:
            continue
        if not follows_groups(items, bins, choice, apart, together):
            continue
        placed = [i for i, n in zip(items, choice, strict=True) if n is not None]
        volume = measure(placed) if measure else sum(int(i.volume) for i in placed)
        cost = sum(int(bins[n].cost) for n in used)
        if volume in lowest and lowest[volume] <= cost:
            continue
        if all(
            fits(
                tuple(i for i, chosen in enumerate(choice) if chosen == n),
                bins[n],
            )
            for n in used
        ):
            lowest[volume] = cost
    return lowest


def follows_groups(
    items: Sequence[Item],
    bins: Sequence[Bin],
    choice: Sequence[int | None],
    apart: Sequence[Sequence[str]],
    together: Sequence[str],
) -> bool:
    """Tell if the rules about groups accept what is in each bin."""
    pairs = [list(pair) for pair in apart] + [list(pair)[::-1] for pair in apart]
    for n, bin in enumerate(bins):
        new = [i for i, chosen in zip(items, choice, strict=True) if chosen == n]
        if any(i.only_in is not None and bin.name not in i.only_in for i in new):
            return False
        for number, item in enumerate(new):
            others = new[:number] + new[number + 1 :] + [p.item for p in bin.fixed]
            if any([item.group, other.group] in pairs for other in others):
                return False
    for group in together:
        places = {n for i, n in zip(items, choice, strict=True) if i.group == group}
        homes = {
            n for n, bin in enumerate(bins) for p in bin.fixed if p.item.group == group
        }
        if places and places != {None} and len(places | homes) > 1:
            return False
    return True


def get_cells(placement: Placement | Space) -> Cells:
    return frozenset(
        product(
            *(
                range(int(start), int(start + side))
                for start, side in zip(placement.position, placement.size, strict=True)
            )
        )
    )


@lru_cache(maxsize=100)
def get_places(item: Item, size: Cell) -> tuple[Cells, ...]:
    """Return the cells of an item in each position and rotation."""
    places = set()
    for rotation in item.rotations:
        sides = [int(side) for side in rotation.apply(item.size)]
        for corner in product(
            *(range(b - a + 1) for a, b in zip(sides, size, strict=True))
        ):
            places.add(
                frozenset(
                    product(
                        *(range(c, c + a) for c, a in zip(corner, sides, strict=True))
                    )
                )
            )
    return tuple(sorted(places, key=sorted))


def can_fill(items: Sequence[Item], size: Cell, fixed: Sequence[Cells] = ()) -> bool:
    """Tell if the items fit. It keeps only the way that it is trying.

    Each cell is one bit of a number, to check fast if two items overlap.
    """
    bits = {cell: 1 << n for n, cell in enumerate(product(*map(range, size)))}
    # A zone can overlap another one, or be partly inside a shelf.
    taken = {cell for cells in fixed for cell in cells}
    taken_at_first = sum(bits[cell] for cell in taken)
    free = len(bits) - taken_at_first.bit_count()
    if sum(int(item.volume) for item in items) > free:
        return False
    options = [
        [sum(bits[cell] for cell in place) for place in get_places(item, size)]
        for item in sorted(items, key=lambda item: -item.volume)
    ]

    def place_from(n: int, taken: int) -> bool:
        return n == len(options) or any(
            not taken & place and place_from(n + 1, taken | place)
            for place in options[n]
        )

    return place_from(0, taken_at_first)


def is_balanced(items: Sequence[Item], places: Sequence[Cells], bin: Bin) -> bool:
    """Tell if the center of gravity is in its limits. Each cell has its own weight."""
    weights = [
        (cell, Fraction(item.weight) / len(cells))
        for item, cells in zip(items, places, strict=True)
        for cell in cells
    ]
    total = sum(weight for _, weight in weights)
    if bin.balance is None or not total:
        return True
    for axis, limits in ((0, bin.balance.width), (2, bin.balance.depth)):
        center = sum((cell[axis] + Fraction(1, 2)) * weight for cell, weight in weights)
        part = center / total / int(bin.size[axis])
        if limits is not None and not limits[0] <= part <= limits[1]:
            return False
    return True


def are_axles_right(items: Sequence[Item], places: Sequence[Cells], bin: Bin) -> bool:
    """Tell if each axle holds what it can, also after each stop."""
    for after in {0, *(item.stop or 0 for item in items)}:
        for axle, other in zip(bin.axles, bin.axles[::-1], strict=True):
            distance = Fraction(other.position - axle.position)
            load = Fraction(axle.empty_load)
            for item, cells in zip(items, places, strict=True):
                if item.stop is None or item.stop > after:
                    for _, _, z in cells:
                        far = Fraction(other.position) - z - Fraction(1, 2)
                        load += Fraction(item.weight) / len(cells) * far / distance
            if not 0 <= load <= Fraction(axle.max_load):
                return False
    return True


def add_axles(rng: Random, bins: Sequence[Bin]) -> list[Bin]:
    """Return the same bins, most of them with two axles."""
    axles = {}
    for bin in bins:
        if rng.random() < 0.85:
            depth = int(bin.depth)
            first = rng.choice((-1, 0, 0, 0.5))
            second = rng.choice((depth - 0.5, depth, depth, depth + 1))
            pair = []
            for position in rng.sample((first, second), 2):
                empty = rng.choice((0, 0, 1))
                most = empty + rng.choice((1, 2, 3, 3, 5))
                pair.append(Axle(position, most, empty_load=empty))
            axles[bin] = tuple(pair)
    return [replace_values(bin, axles=axles.get(bin, ())) for bin in bins]


def add_balance(rng: Random, bins: Sequence[Bin]) -> list[Bin]:
    """Return the same bins, most of them with limits for the center of gravity."""

    def choose() -> tuple[float, float] | None:
        low, high = sorted(rng.choice((0, 0.25, 0.4, 0.5, 0.6, 0.75, 1)) for _ in "12")
        return rng.choice((None, (low, high), (0.4, 0.6)))

    balances = {}
    for bin in bins:
        width, depth = choose(), choose()
        if width is not None or depth is not None:
            balances[bin] = Balance(width=width, depth=depth)
    return [replace_values(bin, balance=balances.get(bin)) for bin in bins]


def get_way(cells: Cells, bin: Bin) -> Cells:
    """Return the cells that an item crosses from its place to the door."""
    way = set()
    for x, y, z in cells:
        if bin.door is Door.LEFT:
            way |= {(n, y, z) for n in range(x)}
        elif bin.door is Door.RIGHT:
            way |= {(n, y, z) for n in range(x, int(bin.width))}
        else:
            way |= {(x, y, n) for n in range(z, int(bin.depth))}
    return frozenset(way) - cells


def get_cells_under(cells: Cells) -> Cells:
    return frozenset((x, y - 1, z) for x, y, z in cells) - cells


def can_load(
    items: Sequence[Item], places: Sequence[Cells], bin: Bin, fixed: Sequence[Cells]
) -> bool:
    """Tell if there is an order to load the items, trying all of them."""
    ways = [get_way(cells, bin) for cells in places]
    under = [get_cells_under(cells) for cells in places]

    def is_good(order: Sequence[int]) -> bool:
        stops = [items[n].stop or 0 for n in order]
        if stops != sorted(stops, reverse=True):
            return False
        inside = set().union(*fixed)
        for step, n in enumerate(order):
            if ways[n] & inside:
                return False
            if any(under[n] & places[later] for later in order[step + 1 :]):
                return False
            inside |= places[n]
        return True

    return any(is_good(order) for order in permutations(range(len(items))))


def can_fill_by_the_door(
    items: Sequence[Item], bin: Bin, fixed: Sequence[Cells], zones: Sequence[Cells]
) -> bool:
    """Tell if the items can go in one by one, trying every order and every place.

    Each cell is one bit of a number, as in can_fill().
    """
    size = int(bin.width), int(bin.height), int(bin.depth)
    bits = {cell: 1 << n for n, cell in enumerate(product(*map(range, size)))}

    def to_number(cells: Cells) -> int:
        return sum(bits[cell] for cell in cells if cell in bits)

    inside_at_first = to_number(frozenset().union(*fixed))
    closed = to_number(frozenset().union(*zones))
    options = {
        item: [
            tuple(map(to_number, (cells, get_way(cells, bin), get_cells_under(cells))))
            for cells in get_places(item, size)
        ]
        for item in items
    }

    @cache
    def load(left: tuple[int, ...], inside: int, under: int) -> bool:
        """under has the cells just under what is already loaded."""
        if not left:
            return True
        last = max(items[n].stop or 0 for n in left)
        for n in left:
            if (items[n].stop or 0) == last:
                rest = tuple(m for m in left if m != n)
                for cells, way, below in options[items[n]]:
                    if not cells & (inside | closed | under) and not way & inside:
                        if load(rest, inside | cells, under | below):
                            return True
        return False

    return load(tuple(range(len(items))), inside_at_first, 0)


def try_all(
    items: Sequence[Item], size: Cell, fixed: Sequence[Cells] = ()
) -> Iterator[list[Cells]]:
    if not items:
        yield []
        return
    for places in try_all(items[:-1], size, fixed):
        for place in get_places(items[-1], size):
            if not any(place & other for other in (*places, *fixed)):
                yield [*places, place]


def follows_rules(
    items: Sequence[Item],
    places: Sequence[Cells],
    min_support: Fraction,
    first_fixed: int,
    levels: Sequence[int],
    limits: Sequence[Decimal | None],
) -> bool:
    """Tell if the rules accept some items. The last ones are fixed: they can float.

    levels has the number of the shelf that is under each height, or 0.
    """
    on_shelf = Counter[int]()
    for item, cells in zip(items, places, strict=True):
        on_shelf[levels[min(y for _, y, _ in cells)]] += int(item.weight)
    for n, limit in enumerate(limits, 1):
        if limit is not None and on_shelf[n] > limit:
            return False

    if not are_stacks_right(items, places, levels):
        return False

    owner = {cell: n for n, cells in enumerate(places) for cell in cells}
    held = [Fraction(0)] * len(items)

    # From the highest one, so that each item already has all that it holds.
    for n in sorted(range(len(items)), key=lambda n: -min(y for _, y, _ in places[n])):
        item = items[n]
        floor = min(y for _, y, _ in places[n])
        base = [(x, z) for x, y, z in places[n] if y == floor]

        if not item.stackable:
            for x, y, z in owner:
                is_above = y > floor and levels[y] == levels[floor]
                if is_above and (x, z) in base and owner[x, y, z] != n:
                    return False
        if item.max_weight_on_top is not None:
            if held[n] > Fraction(item.max_weight_on_top):
                return False
        if floor == 0 or levels[floor - 1] == -1:
            continue

        below = Counter(
            owner[x, floor - 1, z] for x, z in base if (x, floor - 1, z) in owner
        )
        touching = sum(below.values())
        if n < first_fixed and Fraction(touching, len(base)) < min_support:
            return False
        for other, cells in below.items():
            weight = Fraction(item.weight) + held[n]
            held[other] += weight * Fraction(cells, touching)
    return True


def are_stacks_right(
    items: Sequence[Item], places: Sequence[Cells], levels: Sequence[int]
) -> bool:
    """Tell if only_on_top and max_stack accept some items, looking at every stack."""
    if all(item.only_on_top is None and item.max_stack is None for item in items):
        return True

    numbers = range(len(items))
    bases = [{(x, z) for x, _, z in cells} for cells in places]
    lowest = [min(y for _, y, _ in cells) for cells in places]
    highest = [max(y for _, y, _ in cells) for cells in places]
    above = [
        [
            m
            for m in numbers
            if lowest[m] > highest[n]
            and levels[lowest[m]] == levels[lowest[n]]
            and bases[m] & bases[n]
        ]
        for n in numbers
    ]
    for n in numbers:
        accepted = items[n].only_on_top
        if accepted is not None and any(
            items[m].group not in accepted for m in above[n]
        ):
            return False

    stacks = [[n] for n in numbers]
    while stacks:
        stack = stacks.pop()
        limits = [items[n].max_stack for n in stack if items[n].max_stack is not None]
        if limits and len(stack) > min(limits):
            return False
        last = stack[-1]
        stacks += [
            [*stack, n] for n in above[last] if items[n].name == items[last].name
        ]
    return True
