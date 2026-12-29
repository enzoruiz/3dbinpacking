"""The independent check: each kind of problem, the exact limits, and random bins."""

import ast
import inspect
import random
from collections import Counter
from decimal import Decimal
from fractions import Fraction
from time import perf_counter

import pytest

from py3dbp import Bin, Goal, Item, Rotation, checker
from py3dbp.checker import find_bin_problems, find_problems
from py3dbp.result import PackedBin, PackingResult, Placement

BIN = Bin("bin", 4, 4, 4)
CUBE = Item("cube", 1, 1, 1)


def place(item, *position, rotation=Rotation.WHD):
    return Placement(item, tuple(Decimal(str(value)) for value in position), rotation)


def pack(*placements, bin=BIN):
    return PackedBin(bin, placements)


def make_result(*bins, items=None, given_bins=None, unplaced=(), **options):
    placed = [placement.item for packed in bins for placement in packed.placements]
    values = {
        "items": tuple([*placed, *unplaced] if items is None else items),
        "given_bins": tuple(
            [packed.bin for packed in bins] if given_bins is None else given_bins
        ),
        "bins": bins,
        "unplaced": tuple(unplaced),
        "goal": Goal.FEWEST_BINS,
        "min_support": Decimal(0),
        "cost_bound": Decimal(0),
        "volume_bound": Decimal(10**9),
    }
    return PackingResult(**{**values, **options})


# One bin: each kind of problem.


@pytest.mark.parametrize("axis", range(3))
@pytest.mark.parametrize("value", [Decimal("-0.001"), Decimal("3.001")])
def test_an_item_out_of_the_bin(axis, value):
    position = [0, 0, 0]
    position[axis] = value
    side = ("width", "height", "depth")[axis]
    where = ", ".join(map(str, position))

    assert find_bin_problems(pack(place(CUBE, *position))) == [
        f"cube at ({where}) is out of the bin in {side}"
    ]


def test_items_that_overlap():
    big = Item("big", 2, 2, 2)
    assert find_bin_problems(pack(place(big, 0, 0, 0), place(CUBE, 1, 1, 1))) == [
        "big at (0, 0, 0) overlaps cube at (1, 1, 1)"
    ]


def test_too_much_weight():
    bin = Bin("bin", 4, 4, 4, max_weight="0.29")
    items = [place(Item("a", 1, 1, 1, 0.1), x, 0, 0) for x in range(3)]
    assert find_bin_problems(pack(*items, bin=bin)) == [
        "the items weigh more than the limit of 0.29"
    ]


def test_a_rotation_that_is_not_allowed():
    item = Item("tall", 1, 3, 2, rotations=[Rotation.WHD, Rotation.DHW])
    placement = place(item, 0, 0, 0, rotation=Rotation.HWD)
    assert find_bin_problems(pack(placement)) == [
        "tall at (0, 0, 0) has a rotation that is not allowed: HWD"
    ]


def test_the_rotated_size_is_the_one_that_counts():
    item = Item("long", 4, 1, 1)
    assert find_bin_problems(pack(place(item, 3, 0, 0))) == [
        "long at (3, 0, 0) is out of the bin in width"
    ]
    assert find_bin_problems(pack(place(item, 3, 0, 0, rotation=Rotation.HWD))) == []


def test_an_item_without_enough_support():
    packed = pack(
        place(Item("base", 3, 1, 4), 0, 0, 0), place(Item("top", 4, 1, 4), 0, 1, 0)
    )
    assert find_bin_problems(packed, "0.76") == [
        "top at (0, 1, 0) has less support than 0.76"
    ]


def test_an_item_that_floats():
    packed = pack(place(CUBE, 0, "0.001", 0))
    assert find_bin_problems(packed) == []
    assert find_bin_problems(packed, "0.001") == [
        "cube at (0, 0.001, 0) has less support than 0.001"
    ]


@pytest.mark.parametrize("height", [1, 3])
def test_nothing_can_be_above_a_fragile_item(height):
    lamp = Item("lamp", 2, 1, 2, stackable=False)
    packed = pack(place(lamp, 0, 0, 0), place(CUBE, 1, height, 1))
    assert find_bin_problems(packed) == [
        f"cube at (1, {height}, 1) is above lamp at (0, 0, 0), which is not stackable"
    ]


def test_too_much_weight_on_top_counts_the_whole_stack():
    base = Item("base", 1, 1, 1, max_weight_on_top="1.9")
    box = Item("box", 1, 1, 1, 1)
    packed = pack(place(base, 0, 0, 0), place(box, 0, 1, 0), place(box, 0, 2, 0))
    assert find_bin_problems(packed) == [
        "base at (0, 0, 0) holds more weight than its limit of 1.9"
    ]


# One bin: valid limits.


def test_faces_can_touch():
    cubes = [
        place(Item("a", 2, 2, 2), x, y, z)
        for x in (0, 2)
        for y in (0, 2)
        for z in (0, 2)
    ]
    assert find_bin_problems(pack(*cubes), 1) == []


def test_sizes_are_exact():
    # With floats, 0.1 + 0.2 is more than 0.3.
    first, second = Item("a", 0.1, 1, 1), Item("b", 0.2, 1, 1)
    bin = Bin("bin", 0.3, 1, 1)
    packed = pack(place(first, 0, 0, 0), place(second, 0.1, 0, 0), bin=bin)
    assert find_bin_problems(packed) == []


def test_a_tiny_overlap_is_still_an_overlap():
    tiny = "0." + "9" * 40
    problems = find_bin_problems(pack(place(CUBE, 0, 0, 0), place(CUBE, tiny, 0, 0)))
    assert problems == [f"cube at (0, 0, 0) overlaps cube at ({tiny}, 0, 0)"]


def test_the_exact_weight_limit_is_valid():
    bin = Bin("bin", 4, 4, 4, max_weight=0.3)
    items = [place(Item("a", 1, 1, 1, 0.1), x, 0, 0) for x in range(3)]
    assert find_bin_problems(pack(*items, bin=bin)) == []


def test_the_exact_support_is_valid():
    packed = pack(
        place(Item("base", 0.3, 1, 1), 0, 0, 0), place(Item("top", 1, 1, 1), 0, 1, 0)
    )
    assert find_bin_problems(packed, 0.3) == []
    assert find_bin_problems(packed, Decimal("0.3")) == []
    assert len(find_bin_problems(packed, "0.3000000000000000000000000000001")) == 1


def test_several_items_can_support_one():
    leg = Item("leg", 1, 1, 4)
    table = place(Item("table", 4, 1, 4), 0, 1, 0)
    packed = pack(place(leg, 0, 0, 0), place(leg, 3, 0, 0), table)
    assert find_bin_problems(packed, "0.5") == []
    assert len(find_bin_problems(packed, "0.51")) == 1


def test_a_load_is_split_in_proportion_to_the_contact():
    # The base has 2/3 of the contact, and only the plank passes the weight on.
    def make(limit, side_limit):
        base = Item("base", 2, 1, 1, max_weight_on_top=limit)
        side = Item("side", 1, 1, 1, max_weight_on_top=side_limit)
        plank, box = Item("plank", 3, 1, 1, 1), Item("box", 1, 1, 1, 2)
        return pack(
            place(base, 0, 0, 0),
            place(side, 2, 0, 0),
            place(plank, 0, 1, 0),
            place(box, 0, 2, 0),
        )

    assert find_bin_problems(make(2, 1)) == []
    assert find_bin_problems(make("1.99999999999999999999", 1)) == [
        "base at (0, 0, 0) holds more weight than its limit of 1.99999999999999999999"
    ]
    assert find_bin_problems(make(2, "0.99999999999999999999")) == [
        "side at (2, 0, 0) holds more weight than its limit of 0.99999999999999999999"
    ]


def test_a_thin_gap_passes_no_weight_and_gives_no_support():
    base = Item("base", 1, 1, 1, max_weight_on_top=0)
    box = Item("box", 1, 1, 1, 5)
    gap = "1." + "0" * 30 + "1"
    packed = pack(place(base, 0, 0, 0), place(box, 0, gap, 0))

    assert find_bin_problems(packed) == []
    assert len(find_bin_problems(packed, "0.1")) == 1
    assert len(find_bin_problems(pack(place(base, 0, 0, 0), place(box, 0, 1, 0)))) == 1


def test_items_can_be_beside_or_below_a_fragile_one():
    lamp = Item("lamp", 1, 1, 1, stackable=False)
    packed = pack(place(CUBE, 0, 0, 0), place(lamp, 0, 1, 0), place(CUBE, 1, 2, 0))
    assert find_bin_problems(packed) == []


# The whole result.


def test_a_correct_result_has_no_problems():
    other = Item("other", 9, 9, 9)
    result = make_result(
        pack(place(CUBE, 0, 0, 0), place(CUBE, 1, 0, 0)),
        pack(place(CUBE, 0, 0, 0)),
        items=[Item("cube", 1.0, "1.0", 1), other, CUBE, CUBE],
        unplaced=[other],
        given_bins=[BIN, BIN, BIN],
    )
    assert find_problems(result) == []


def test_nothing_packed_is_a_correct_result():
    assert find_problems(make_result()) == []
    assert find_problems(make_result(unplaced=[CUBE], given_bins=[BIN])) == []


def test_problems_say_which_bin_and_use_the_support_of_the_result():
    good, bad = pack(place(CUBE, 0, 0, 0)), pack(place(CUBE, 0, 1, 0))
    assert find_problems(make_result(good, bad)) == []
    assert find_problems(make_result(good, bad, min_support=Decimal(1))) == [
        "bin 2 (bin): cube at (0, 1, 0) has less support than 1.0"
    ]


@pytest.mark.parametrize(
    ("items", "unplaced", "given", "found"),
    [
        ([CUBE, CUBE], [], 2, 1),  # lost
        ([CUBE], [CUBE], 1, 2),  # placed and unplaced
        ([], [], 0, 1),  # made up
    ],
)
def test_each_given_item_must_be_there_once(items, unplaced, given, found):
    result = make_result(pack(place(CUBE, 0, 0, 0)), items=items, unplaced=unplaced)
    assert find_problems(result) == [
        f"item cube: {given} given, but {found} in the result"
    ]


def test_an_item_with_other_values_is_another_item():
    changed = Item("cube", 1, 1, 1, stackable=False)
    result = make_result(pack(place(changed, 0, 0, 0)), items=[CUBE])
    assert find_problems(result) == [
        "item cube: 1 given, but 0 in the result",
        "item cube: 0 given, but 1 in the result",
    ]


@pytest.mark.parametrize(("given", "used"), [([], 1), ([BIN], 2)])
def test_each_used_bin_must_be_a_given_one_and_used_once(given, used):
    result = make_result(*[pack(place(CUBE, 0, 0, 0))] * used, given_bins=given)
    assert find_problems(result) == [f"bin bin: {len(given)} given, but {used} used"]


def test_fill_bin_uses_only_one_bin():
    packed = pack(place(CUBE, 0, 0, 0))
    assert find_problems(make_result(packed, goal=Goal.FILL_BIN)) == []
    assert find_problems(make_result(packed, packed, goal=Goal.FILL_BIN)) == [
        "the goal is to fill one bin, but 2 are used"
    ]


def test_a_used_bin_needs_items():
    assert find_problems(make_result(pack())) == [
        "bin 1 (bin): it is used, but it has no items"
    ]


# Against a slow and simple version.


def share(a, b, c, d):
    return max(min(b, d) - max(a, c), 0)


class Naive:
    """Compare every item with all the others, with fractions."""

    def __init__(self, packed, min_support):
        self.packed = packed
        self.min_support = Fraction(min_support)
        self.boxes = []
        for p in packed.placements:
            low = [Fraction(value) for value in p.position]
            size = [Fraction(value) for value in p.size]
            high = [a + b for a, b in zip(low, size, strict=True)]
            self.boxes.append((p.item, low, high))

    def get_contact(self, a, b):
        (_, low, high), (_, other_low, other_high) = a, b
        return share(low[0], high[0], other_low[0], other_high[0]) * share(
            low[2], high[2], other_low[2], other_high[2]
        )

    def get_below(self, box):
        height = box[1][1]
        if height == 0:
            return []
        pairs = [(b, self.get_contact(box, b)) for b in self.boxes if b[2][1] == height]
        return [(b, area) for b, area in pairs if area]

    def get_load(self, box):
        load = Fraction(0)
        for above in self.boxes:
            below = self.get_below(above)
            area = sum(a for b, a in below if b is box)
            if area:
                weight = Fraction(above[0].weight) + self.get_load(above)
                load += weight * area / sum(a for _, a in below)
        return load

    def count_problems(self):
        found = Counter()
        limits = [Fraction(side) for side in self.packed.bin.size]
        for n, box in enumerate(self.boxes):
            item, low, high = box
            if any(a < 0 for a in low) or any(map(Fraction.__gt__, high, limits)):
                found["is out of the bin"] += 1

            for other in self.boxes[n + 1 :]:
                height = share(low[1], high[1], other[1][1], other[2][1])
                found["overlaps"] += bool(height and self.get_contact(box, other))

            if low[1] != 0:
                area = sum(area for _, area in self.get_below(box))
                base = (high[0] - low[0]) * (high[2] - low[2])
                found["has less support"] += area / base < self.min_support

            if not item.stackable:
                for other in self.boxes:
                    if other[1][1] >= high[1] and self.get_contact(box, other):
                        found["is not stackable"] += 1

            limit = item.max_weight_on_top
            if limit is not None and self.get_load(box) > Fraction(limit):
                found["holds more weight"] += 1

        total = sum(Fraction(item.weight) for item, _, _ in self.boxes)
        found["the items weigh more"] += total > Fraction(self.packed.bin.max_weight)
        return +found


def make_random_bin(rng):
    """Put items at random, most of them on the floor or on top of another."""
    placements = []
    for n in range(rng.randint(1, 9)):
        item = Item(
            f"i{n}",
            *(rng.choice(["0.5", 1, "1.1", 2]) for _ in range(3)),
            rng.randint(0, 3),
            stackable=rng.random() < 0.85,
            max_weight_on_top=rng.choice([None, None, 1, "2.5", 4]),
        )
        tops = [Decimal(0)] + [p.position[1] + p.size[1] for p in placements]
        height = rng.choice([*tops, *tops, Decimal("0.7")])
        x, z = (rng.choice([0, "0.5", 1, "1.1", 2, 3]) for _ in range(2))
        placement = place(item, x, height, z, rotation=rng.choice(list(Rotation)))
        trial = Naive(pack(*placements, placement, bin=Bin("bin", 4, 4, 4, 99)), 0)
        # Most of the wrong places are left out, so that there are tall stacks too.
        found = trial.count_problems()
        if not (found["overlaps"] or found["is out of the bin"]) or rng.random() < 0.05:
            placements.append(placement)
    return pack(*placements, bin=Bin("bin", 4, 4, 4, rng.choice([5, 10, 99])))


def test_the_check_matches_a_simple_one_on_random_bins():
    rng = random.Random(1)
    seen = Counter()
    for _ in range(400):
        packed = make_random_bin(rng)
        if not packed.placements:
            continue
        support = rng.choice(["0", "0.25", "0.5", "1"])
        expected = Naive(packed, support).count_problems()
        problems = find_bin_problems(packed, support)

        found = Counter(kind for p in problems for kind in expected if kind in p)
        assert found == expected, packed
        assert len(problems) == expected.total(), packed
        seen.update(expected.keys() or ["valid"])

    assert len(seen) == 7
    assert min(seen.values()) >= 10, seen


def test_a_thousand_items_are_checked_fast():
    item = Item("a", 0.1, 0.1, 0.1, 1, max_weight_on_top=9)
    tenths = [Decimal(n) / 10 for n in range(10)]
    cubes = [place(item, x, y, z) for y in tenths for x in tenths for z in tenths]
    packed = pack(*cubes, bin=Bin("bin", 1, 1, 1, 1000))

    start = perf_counter()
    assert find_bin_problems(packed, 1) == []
    assert perf_counter() - start < 1


def test_the_check_shares_no_code_with_the_search():
    nodes = ast.walk(ast.parse(inspect.getsource(checker)))
    imports = [node for node in nodes if isinstance(node, ast.ImportFrom)]
    assert {node.module for node in imports if node.level} == {"models", "result"}


def test_a_result_cannot_beat_its_own_bounds():
    packed = pack(place(CUBE, 0, 0, 0))
    exact = make_result(packed, cost_bound=Decimal(1), volume_bound=Decimal(1))
    cheap = make_result(packed, cost_bound=Decimal(2))
    large = make_result(packed, volume_bound=Decimal("0.5"))

    assert find_problems(exact) == []
    assert find_problems(cheap) == ["it costs less than its bound of 2"]
    assert find_problems(large) == ["it places more volume than its bound of 0.5"]


# Fixed items follow the same rules, except the support.


def pack_around(fixed, *placements, **options):
    return pack(*placements, bin=Bin("bin", 4, 4, 4, fixed=fixed, **options))


def test_a_new_item_that_overlaps_a_fixed_one():
    packed = pack_around([place(Item("big", 2, 2, 2), 0, 0, 0)], place(CUBE, 1, 1, 1))
    assert find_bin_problems(packed) == ["big at (0, 0, 0) overlaps cube at (1, 1, 1)"]


def test_the_weight_of_the_fixed_items_counts():
    heavy = Item("heavy", 1, 1, 1, 2)
    fixed = [place(heavy, 0, 0, 0)]
    packed = pack_around(fixed, place(heavy, 1, 0, 0), max_weight=3)
    assert find_bin_problems(packed) == ["the items weigh more than the limit of 3"]


def test_a_new_item_above_a_fixed_one_that_is_not_stackable():
    vase = Item("vase", 1, 1, 1, stackable=False)
    packed = pack_around([place(vase, 0, 0, 0)], place(CUBE, 0, 3, 0))
    assert find_bin_problems(packed) == [
        "cube at (0, 3, 0) is above vase at (0, 0, 0), which is not stackable"
    ]


def test_a_fixed_item_above_a_new_one_that_is_not_stackable():
    vase = Item("vase", 1, 1, 1, stackable=False)
    packed = pack_around([place(CUBE, 0, 3, 0)], place(vase, 0, 0, 0))
    assert find_bin_problems(packed) == [
        "cube at (0, 3, 0) is above vase at (0, 0, 0), which is not stackable"
    ]


def test_the_weight_on_a_fixed_item_goes_down_through_the_others():
    weak = Item("weak", 1, 1, 1, max_weight_on_top=3)
    middle = Item("middle", 1, 1, 1, 2)
    fixed = [place(weak, 0, 0, 0), place(middle, 0, 1, 0)]

    def add(weight):
        return pack_around(fixed, place(Item("new", 1, 1, 1, weight), 0, 2, 0))

    assert find_bin_problems(add(1)) == []
    assert find_bin_problems(add("1.1")) == [
        "weak at (0, 0, 0) holds more weight than its limit of 3"
    ]


def test_a_fixed_item_can_float_but_the_new_ones_need_support():
    fixed = [place(CUBE, 0, 2, 0)]
    assert find_bin_problems(pack_around(fixed, place(CUBE, 0, 3, 0)), 1) == []
    assert find_bin_problems(pack_around(fixed, place(CUBE, 1, 3, 0)), 1) == [
        "cube at (1, 3, 0) has less support than 1.0"
    ]


def test_a_fixed_item_is_not_a_given_one():
    packed = pack_around([place(CUBE, 0, 0, 0)], place(CUBE, 1, 0, 0))
    assert find_problems(make_result(packed, items=[CUBE])) == []
    assert find_problems(make_result(pack_around([place(CUBE, 0, 0, 0)]))) == [
        "bin 1 (bin): it is used, but it has no items"
    ]
