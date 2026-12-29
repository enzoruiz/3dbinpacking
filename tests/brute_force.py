"""The best result of tiny problems, trying everything. Slow and simple on purpose.

It shares no code with the search. Sizes, weights and costs must be whole numbers, and
boxes are drawn in unit cells, so there are no formulas to get wrong.
"""

from collections import Counter
from collections.abc import Iterator, Sequence
from fractions import Fraction
from functools import cache, lru_cache
from itertools import product
from random import Random

from py3dbp.models import UPRIGHT_ROTATIONS, Bin, Goal, Item, Placement, Rotation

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


def add_fixed_items(rng: Random, bin: Bin, with_rules: bool) -> Bin:
    """Return the same bin with some items that are already inside, or without any."""
    fixed: list[Placement] = []
    for n in range(rng.randint(0, 3)):
        item = Item(
            f"fixed-{n}",
            *(rng.randint(1, 2) for _ in range(3)),
            weight=rng.choice((0, 0, 1, 2)),
            stackable=not with_rules or rng.random() < 0.8,
            max_weight_on_top=rng.choice((None, None, 1, 3)) if with_rules else None,
        )
        position = [rng.randint(0, int(side) - 1) for side in bin.size]
        try:
            bin = Bin(
                bin.name,
                *bin.size,
                bin.max_weight,
                cost=bin.cost,
                fixed=[*fixed, Placement(item, position, rng.choice(tuple(Rotation)))],
            )
        except ValueError:  # it does not fit there
            continue
        fixed = list(bin.fixed)
    return bin


def solve(
    items: Sequence[Item],
    bins: Sequence[Bin],
    goal: Goal = Goal.FEWEST_BINS,
    min_support: Fraction = Fraction(0),
) -> dict[int, int]:
    """Return the lowest cost for each volume that can be placed."""

    @cache
    def fits(numbers: tuple[int, ...], bin: Bin) -> bool:
        chosen = [items[n] for n in numbers]
        inside = [placement.item for placement in bin.fixed]
        taken = [get_cells(placement) for placement in bin.fixed]
        size = int(bin.width), int(bin.height), int(bin.depth)
        everything = chosen + inside
        weight = sum(item.weight for item in everything)
        if bin.max_weight is not None and weight > bin.max_weight:
            return False
        if min_support or any(
            not item.stackable or item.max_weight_on_top is not None
            for item in everything
        ):
            return any(
                follows_rules(everything, places + taken, min_support, len(chosen))
                for places in try_all(chosen, size, taken)
            )
        return can_fill(chosen, size, taken)

    lowest: dict[int, int] = {}
    # Each item goes to one of the bins, or stays out (None).
    for choice in product((None, *range(len(bins))), repeat=len(items)):
        used = set(choice) - {None}
        if goal is Goal.FILL_BIN and len(used) > 1:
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


def get_cells(placement: Placement) -> Cells:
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
    taken_at_first = sum(bits[cell] for cells in fixed for cell in cells)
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
) -> bool:
    """Tell if the rules accept some items. The last ones are fixed: they can float."""
    owner = {cell: n for n, cells in enumerate(places) for cell in cells}
    held = [Fraction(0)] * len(items)

    # From the highest one, so that each item already has all that it holds.
    for n in sorted(range(len(items)), key=lambda n: -min(y for _, y, _ in places[n])):
        item = items[n]
        floor = min(y for _, y, _ in places[n])
        base = [(x, z) for x, y, z in places[n] if y == floor]

        if not item.stackable:
            for x, y, z in owner:
                if y > floor and (x, z) in base and owner[x, y, z] != n:
                    return False
        if item.max_weight_on_top is not None:
            if held[n] > Fraction(item.max_weight_on_top):
                return False
        if floor == 0:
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
