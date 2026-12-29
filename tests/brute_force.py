"""The best result of tiny problems, trying everything. Slow and simple on purpose.

It shares no code with the search. Sizes, weights and costs must be whole numbers, and
boxes are drawn in unit cells, so there are no formulas to get wrong.
"""

from collections import Counter
from collections.abc import Iterator, Sequence
from decimal import Decimal
from fractions import Fraction
from functools import cache, lru_cache
from itertools import product
from random import Random

from py3dbp.models import (
    UPRIGHT_ROTATIONS,
    Bin,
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


def solve(
    items: Sequence[Item],
    bins: Sequence[Bin],
    goal: Goal = Goal.FEWEST_BINS,
    min_support: Fraction = Fraction(0),
    apart: Sequence[Sequence[str]] = (),
    together: Sequence[str] = (),
) -> dict[int, int]:
    """Return the lowest cost for each volume that can be placed."""

    @cache
    def fits(numbers: tuple[int, ...], bin: Bin) -> bool:
        chosen = [items[n] for n in numbers]
        inside = [placement.item for placement in bin.fixed]
        taken = [get_cells(placement) for placement in bin.fixed]
        zones = [get_cells(zone) for zone in bin.blocked]
        levels = [0] * int(bin.height)  # the number of the shelf under each cell
        for n, shelf in enumerate(sorted(bin.shelves, key=lambda s: s.height), 1):
            bottom, top = int(shelf.height), int(shelf.height + shelf.thickness)
            levels[bottom:top] = [-1] * (top - bottom)
            levels[top:] = [n] * (len(levels) - top)
            zones.append(
                frozenset(
                    product(
                        range(int(bin.width)), range(bottom, top), range(int(bin.depth))
                    )
                )
            )
        limits = [
            shelf.max_weight for shelf in sorted(bin.shelves, key=lambda s: s.height)
        ]
        size = int(bin.width), int(bin.height), int(bin.depth)
        everything = chosen + inside
        weight = sum(item.weight for item in everything)
        if bin.max_weight is not None and weight > bin.max_weight:
            return False
        if (
            min_support
            or any(limit is not None for limit in limits)
            or any(
                not item.stackable or item.max_weight_on_top is not None
                for item in everything
            )
        ):
            return any(
                follows_rules(
                    everything, places + taken, min_support, len(chosen), levels, limits
                )
                for places in try_all(chosen, size, taken + zones)
            )
        return can_fill(chosen, size, taken + zones)

    lowest: dict[int, int] = {}
    # Each item goes to one of the bins, or stays out (None).
    for choice in product((None, *range(len(bins))), repeat=len(items)):
        used = set(choice) - {None}
        if goal is Goal.FILL_BIN and len(used) > 1:
            continue
        if not follows_groups(items, bins, choice, apart, together):
            continue
        volume = sum(
            int(item.volume)
            for item, n in zip(items, choice, strict=True)
            if n is not None
        )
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
