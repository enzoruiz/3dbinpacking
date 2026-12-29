"""The cases of the benchmarks: made here at random, or from OR-Library."""

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from random import Random
from urllib.request import urlopen

from py3dbp import ALL_ROTATIONS, Bin, Goal, Item

DATA = Path(__file__).parent / "data"
OR_LIBRARY = "https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/"

Cut = tuple[int, int, int]


@dataclass(frozen=True)
class Case:
    name: str
    items: list[Item]
    bins: list[Bin]
    goal: Goal = Goal.FEWEST_BINS
    options: dict[str, float] = field(default_factory=dict)


def make_perfect_cut(number: int, seed: int, **options: float) -> Case:
    """Cut a whole bin into items, so one bin is always enough and ends full."""
    random = Random(seed)
    pieces: list[Cut] = [(100, 100, 100)]
    while len(pieces) < number:
        # The largest pieces are cut first, so the items have similar sizes.
        pieces.sort(key=lambda size: size[0] * size[1] * size[2])
        size = pieces.pop()
        axis = size.index(max(size))
        length = random.randint(max(1, size[axis] // 4), max(1, size[axis] * 3 // 4))
        for part in (length, size[axis] - length):
            pieces.append((*size[:axis], part, *size[axis + 1 :]))  # type: ignore[arg-type]

    items = []
    for n, size in enumerate(pieces):
        width, height, depth = random.sample(size, 3)
        items.append(Item(f"item {n}", width, height, depth, 1))
    random.shuffle(items)
    return Case(
        f"{number} items, seed {seed}",
        items,
        [Bin("bin", 100, 100, 100)] * number,
        options=options,
    )


def make_shipment(number: int, seed: int) -> Case:
    """Different items with a weight, and three kinds of bins with their cost."""
    random = Random(seed)
    items = [
        Item(
            f"item {n}",
            *(random.randint(5, 40) for _ in range(3)),
            random.randint(1, 20),
        )
        for n in range(number)
    ]
    bins = [Bin("small", 40, 40, 40, 100, cost=4)] * number
    bins += [Bin("medium", 60, 50, 50, 250, cost=8)] * number
    bins += [Bin("large", 80, 60, 60, 500, cost=14)] * number
    return Case(f"{number} items, seed {seed}", items, bins)


def make_fragile(number: int, seed: int) -> Case:
    """More items than fit in one bin, with limits on what goes on top of them."""
    random = Random(seed)
    items = [
        Item(
            f"item {n}",
            *(random.randint(10, 60) for _ in range(3)),
            random.randint(1, 30),
            stackable=random.random() > 0.1,
            max_weight_on_top=random.choice((None, 20, 100)),
        )
        for n in range(number)
    ]
    return Case(
        f"{number} items, seed {seed}",
        items,
        [Bin("bin", 150, 200, 150)],
        Goal.FILL_BIN,
        {"min_support": 0.8},
    )


def read_or_library(file: str) -> Iterator[Case]:
    """Read a thpack file, and download it the first time."""
    path = DATA / f"{file}.txt"
    if not path.exists():
        DATA.mkdir(exist_ok=True)
        with urlopen(f"{OR_LIBRARY}{file}.txt", timeout=60) as answer:
            path.write_bytes(answer.read())

    lines = ([int(word) for word in line.split()] for line in path.open())
    fills_one = file != "thpack9"
    for _ in range(next(lines)[0]):
        name = f"{file} {next(lines)[0]}"
        length, width, height = next(lines)
        items: list[Item] = []
        for _ in range(next(lines)[0]):
            row = next(lines)
            if len(row) == 7:  # some lines of thpack9 lack a 1: 3 6 1 9 12 1 20
                row.insert(4, 1)
            kind, a, a_up, b, b_up, c, c_up, count = row
            can_be_up = (a_up, c_up, b_up)  # in the order of the sides of the item
            items += [
                Item(
                    f"type {kind}",
                    a,
                    c,
                    b,
                    rotations=[r for r in ALL_ROTATIONS if can_be_up[r.value[1]]],
                )
            ] * count
        bin = Bin("container", length, height, width)
        if fills_one:
            yield Case(name, items, [bin], Goal.FILL_BIN)
        else:
            yield Case(name, items, [bin] * len(items))


def read_first(file: str) -> Callable[[int], list[Case]]:
    return lambda number: [
        case for _, case in zip(range(number), read_or_library(file), strict=False)
    ]


# For each group, how to make its first cases.
GROUPS: dict[str, Callable[[int], list[Case]]] = {
    **{
        f"cut-{size}": lambda number, size=size: [  # type: ignore[misc]
            make_perfect_cut(size, seed) for seed in range(number)
        ]
        for size in (10, 20, 50, 100, 200, 400, 1000)
    },
    "cut-50-support": lambda number: [
        make_perfect_cut(50, seed, min_support=0.8) for seed in range(number)
    ],
    "fragile-200": lambda number: [make_fragile(200, seed) for seed in range(number)],
    "fragile-400": lambda number: [make_fragile(400, seed) for seed in range(number)],
    "ship-20": lambda number: [make_shipment(20, seed) for seed in range(number)],
    "ship-80": lambda number: [make_shipment(80, seed) for seed in range(number)],
    **{f"thpack{n}": read_first(f"thpack{n}") for n in range(1, 10)},
}
