"""The free room on the four sides of an item: gap."""

import random
from collections import Counter
from decimal import Decimal
from fractions import Fraction

import pytest
from brute_force import (
    add_axles,
    add_balance,
    add_doors,
    add_gaps,
    add_stacks,
    fill_a_bit,
    get_cells,
    replace_values,
    widen,
)
from test_stacks import check_case

from py3dbp import (
    Axle,
    Balance,
    Bin,
    Door,
    Goal,
    Item,
    PackedBin,
    Placement,
    Reason,
    Rotation,
    Shelf,
    Space,
    choose_bins,
    pack,
)
from py3dbp.checker import find_bin_problems


def cube(name="cube", gap=2, **options):
    return Item(name, 10, 10, 10, gap=gap, **options)


def positions(result):
    """Return where the items of each bin are."""
    return [[p.position for p in packed.placements] for packed in result.bins]


def put(*things, width=60, depth=60, **options):
    """Return a bin with some items, each with its x, y and z."""
    placements = [Placement(item, position) for item, *position in things]
    return PackedBin(Bin("bin", width, 40, depth, **options), placements)


# The model


def test_an_item_has_a_gap():
    plain = Item("a", 1, 1, 1)
    assert plain.gap == 0
    item = Item("a", 1, 1, 1, gap=0.1)
    assert item.gap == Decimal("0.1")
    assert item == Item("a", 1, 1, 1, gap="0.1")
    assert len({plain, item, Item("a", 1, 1, 1, gap=0)}) == 2
    with pytest.raises(TypeError):
        Item("a", 1, 1, 1, 0, None, True, None, None, None, None, None, None, None, 2)


@pytest.mark.parametrize(
    ("gap", "error", "message"),
    [
        (-1, ValueError, "a: gap cannot be negative, got -1"),
        ("wide", ValueError, "a: gap must be a number, got 'wide'"),
        (None, TypeError, "a: gap must be a number, got None"),
    ],
)
def test_the_mistakes_in_the_data(gap, error, message):
    with pytest.raises(error) as raised:
        Item("a", 1, 1, 1, gap=gap)
    assert str(raised.value) == message


def test_the_plain_values_have_the_gap():
    result = pack([cube(gap=0.5), cube(gap=0)], [Bin("b", 11, 20, 11)])
    gaps = [p["item"]["gap"] for p in result.to_dict()["bins"][0]["placements"]]
    assert sorted(gaps) == [0, 0.5]


# The examples of the issue


def test_two_cubes_with_a_gap_between_them():  # E1
    result = pack([cube()] * 2, [Bin("b", 14, 10, 26)])
    assert positions(result) == [[(2, 0, 2), (2, 0, 14)]]
    assert result.is_optimal


def test_a_bin_that_is_too_short_for_the_gap():  # E2
    result = pack([cube()] * 2, [Bin("b", 14, 10, 25)])
    assert len(result.unplaced) == 1
    assert list(result.unplaced_reasons.values()) == [Reason.NO_ROOM]


def test_one_with_a_gap_and_one_without_it():  # E3
    result = pack([cube(), cube(gap=0)], [Bin("b", 14, 10, 24)])
    assert result.is_complete


def test_there_is_no_gap_above_or_below():  # E4
    result = pack([cube()] * 2, [Bin("b", 14, 20, 14)], min_support=1)
    assert positions(result) == [[(2, 0, 2), (2, 10, 2)]]


def test_an_item_that_fits_only_without_its_gap():  # E5
    result = pack([cube()], [Bin("b", 13, 10, 26)])
    assert result.unplaced_reasons == {cube(): Reason.DOES_NOT_FIT}


def test_a_gap_smaller_than_the_unit_of_the_sizes():  # E6
    result = pack([cube(gap=0.25)], [Bin("b", 10.5, 10, 10.5)])
    assert positions(result) == [[(Decimal("0.25"), 0, Decimal("0.25"))]]


def test_a_new_item_keeps_the_gap_of_a_fixed_one():  # E7
    bin = Bin("b", 10, 10, 22, fixed=[Placement(cube("old"), (0, 0, 0))])
    assert positions(pack([cube(gap=0)], [bin])) == [[(0, 0, 12)]]


@pytest.mark.parametrize(
    ("x", "z", "is_right"), [(16, 16, False), (20, 16, True), (16, 20, True)]
)
def test_one_direction_is_enough(x, z, is_right):  # E8
    one, other = cube("one", 5), cube("other", 5)
    found = find_bin_problems(put((one, 5, 0, 5), (other, x, 0, z)))
    message = f"one at (5, 0, 5) and other at ({x}, 0, {z}) are closer than 5"
    assert found == ([] if is_right else [message])


# What the plan does


def test_the_gap_is_on_the_four_sides_when_the_item_is_turned():  # R2
    stick = Item("stick", 30, 10, 10, gap=2)
    assert pack([stick], [Bin("b", 14, 30, 14)]).is_complete
    assert pack([stick], [Bin("b", 34, 10, 14)]).is_complete
    for size in ((13, 30, 14), (14, 30, 13), (33, 10, 14), (34, 10, 13)):
        result = pack([stick], [Bin("b", *size)])
        assert list(result.unplaced_reasons.values()) == [Reason.DOES_NOT_FIT], size


def test_the_larger_gap_counts_and_they_are_not_added():  # R3
    items = [cube("a", 1), cube("b", 3)]
    assert pack(items, [Bin("b", 27, 10, 16)]).is_complete
    assert not pack(items, [Bin("b", 26, 10, 16)]).is_complete


@pytest.mark.parametrize("door", list(Door))
def test_the_side_of_the_door_is_a_wall(door):  # R4
    assert pack([cube()], [Bin("b", 14, 10, 14, door=door)]).is_complete
    for size in ((13, 10, 14), (14, 10, 13)):
        result = pack([cube()], [Bin("b", *size, door=door)])
        assert list(result.unplaced_reasons.values()) == [Reason.DOES_NOT_FIT]


def test_the_distance_to_a_blocked_zone():  # R4
    def put_by(zone, width):
        return pack([cube()], [Bin("b", width, 20, 14, blocked=[zone])])

    low = Space((0, 0, 0), (5, 5, 14))
    assert positions(put_by(low, 19)) == [[(7, 0, 2)]]
    # Lower than the zone it needs more room, but over it there is no distance to keep.
    assert positions(put_by(low, 14)) == [[(2, 5, 2)]]
    full = Space((0, 0, 0), (5, 20, 14))
    result = put_by(full, 18)
    assert list(result.unplaced_reasons.values()) == [Reason.DOES_NOT_FIT]


def test_a_zone_can_be_near_in_one_direction():  # R4
    zone = Space((0, 0, 0), (5, 10, 5))
    result = pack([cube()], [Bin("b", 14, 10, 19, blocked=[zone])])
    assert positions(result) == [[(2, 0, 7)]]


def test_what_is_fixed_can_be_closer_than_its_gap():  # R5
    fixed = [
        Placement(cube("old"), (0, 0, 0)),
        Placement(cube("old"), (10, 0, 0)),
    ]
    zone = Space((0, 0, 10), (20, 10, 1))
    bin = Bin("b", 20, 10, 30, fixed=fixed, blocked=[zone])
    result = pack([cube("new", 5)], [bin])
    assert list(result.unplaced_reasons.values()) == [Reason.DOES_NOT_FIT]
    assert pack([cube("new", 5)], [replace_values(bin, blocked=())]).is_complete
    assert pack([cube("new", 1)], [bin]).check() == []


def test_the_way_to_the_door_needs_no_gap():  # R6
    post = Placement(Item("post", 2, 10, 4), (0, 0, 30))
    bin = Bin("b", 14, 10, 34, fixed=[post], door=Door.FRONT)
    assert positions(pack([cube()] * 2, [bin])) == [[(2, 0, 2), (2, 0, 14)]]
    # Here the way is closed.
    post = Placement(Item("post", 3, 10, 4), (0, 0, 30))
    bin = Bin("b", 14, 10, 34, fixed=[post], door=Door.FRONT)
    result = pack([cube()], [bin])
    assert list(result.unplaced_reasons.values()) == [Reason.DOES_NOT_FIT]


@pytest.mark.parametrize("gap", [0, 2])
def test_there_is_no_place_beside_what_is_fixed(gap):  # R7
    """The gap of the fixed one counts, also for an item without any."""
    fixed = [Placement(cube("old", 3), (0, 0, 2))]
    result = pack([cube("new", gap)], [Bin("b", 14, 10, 24, fixed=fixed)])
    assert list(result.unplaced_reasons.values()) == [Reason.DOES_NOT_FIT]
    assert pack([cube("new", gap)], [Bin("b", 14, 10, 27, fixed=fixed)]).is_complete


def test_a_heavy_item_with_a_gap():  # R7
    def find_reason(shelf_depth):
        bins = [Bin("weak", 14, 10, shelf_depth, 5), Bin("small", 13, 10, 99, 50)]
        item = cube("heavy", weight=9, rotations=Rotation.WHD)
        return list(pack([item], bins).unplaced_reasons.values())

    assert find_reason(14) == [Reason.TOO_HEAVY]
    assert find_reason(13) == [Reason.DOES_NOT_FIT]


def test_an_item_that_is_out_only_for_its_weight():
    """Without its gap the center could be at 5. With it, 7 is the nearest."""
    bin = Bin("b", 14, 10, 40, balance=Balance(depth=(0, 0.15)))
    assert pack([cube("heavy", gap=0, weight=5)], [bin]).is_complete
    result = pack([cube("heavy", weight=5)], [bin])
    assert list(result.unplaced_reasons.values()) == [Reason.BALANCE]


def test_the_gaps_are_not_used_volume():  # R8
    (packed,) = pack([cube()] * 2, [Bin("b", 14, 10, 26)]).bins
    assert packed.used_volume == 2000
    assert packed.volume_usage == pytest.approx(2000 / 3640)
    assert packed.used_size == (10, 10, 22)


@pytest.mark.parametrize("gaps", [(2, 2, 2), (0, 3, 1)])
def test_the_gaps_stay_when_the_load_moves(gaps):  # R9
    items = [cube(str(n), g, weight=1 + 4 * n) for n, g in enumerate(gaps)]
    for limits in ((0.35, 0.45), (0.58, 0.62)):
        bin = Bin("b", 16, 10, 44, balance=Balance(depth=limits))
        result = pack(items, [bin])
        assert result.is_complete
        assert result.check() == []
    axles = [Axle(0, 8), Axle(44, 9)]
    result = pack(items, [Bin("b", 16, 10, 44, axles=axles)])
    assert result.is_complete


def test_a_choice_of_sizes_knows_the_gap():
    bins = [Bin("small", 13, 10, 13), Bin("large", 14, 10, 14, cost=2)]
    choice = choose_bins([[cube()]], bins, 1)
    assert [bin.name for bin in choice.bins] == ["large"]
    assert choice.is_optimal


@pytest.mark.parametrize(
    ("low", "high", "door"),
    [
        ({}, {"stackable": False}, None),
        ({"weight": 9}, {"weight": 1, "max_weight_on_top": 3}, None),
        ({"stop": 2}, {"stop": 1}, Door.FRONT),
    ],
)
def test_what_goes_under_an_item_with_a_gap_leaves_the_corner(low, high, door):
    items = [cube("low", 0, **low), cube("high", 2, **high)]
    result = pack(items, [Bin("b", 14, 20, 14, door=door)], min_support=1)
    assert result.is_complete
    assert result.check() == []


def test_a_large_gap_does_not_leave_out_what_has_none():
    # The wide one only fits without the gap of the other.
    items = [cube("low", 0), cube("high", 2, stackable=False), Item("w", 14, 5, 14)]
    result = pack(items, [Bin("b", 14, 25, 14)], min_support=0.5)
    assert result.is_complete
    assert result.check() == []


def test_the_proof_sees_the_gaps():  # R10
    """Without the gaps all of them fit, so only a search that looks at them knows."""
    result = pack([cube()] * 4, [Bin("b", 26, 10, 26)])
    assert result.is_complete
    result = pack([cube()] * 4, [Bin("b", 26, 10, 25)])
    assert len(result.unplaced) == 2
    assert result.is_optimal


def test_a_gap_that_needs_a_very_small_unit():
    """The unit is a millionth, so the quick sums of sides are not used."""
    items = [cube(gap="0.000001")] * 9
    size = Decimal("30.000004")
    result = pack(items, [Bin("b", size, 10, size)])
    assert result.is_complete
    smaller = Decimal("30.000003")
    assert not pack(items, [Bin("b", size, 10, smaller)]).is_complete


def test_many_different_gaps():
    rng = random.Random(3)
    items = [
        Item(f"item {n}", *(rng.randint(10, 40) for _ in range(3)), gap=n / 10)
        for n in range(60)
    ]
    result = pack(items, [Bin("b", 120, 120, 120)] * 9, min_support=0.7)
    assert result.is_complete


# The check


def test_check_finds_an_item_too_close_to_a_wall():  # R4
    item, out = cube("a"), "is closer than its gap of 2 to a wall, in"
    assert find_bin_problems(put((item, 1, 0, 2))) == [f"a at (1, 0, 2) {out} width"]
    assert find_bin_problems(put((item, 2, 0, 49))) == [f"a at (2, 0, 49) {out} depth"]
    assert find_bin_problems(put((item, 49, 0, 1))) == [
        f"a at (49, 0, 1) {out} width, depth"
    ]
    assert find_bin_problems(put((item, 2, 0, 48))) == []
    assert find_bin_problems(put((item, 48, 30, 2))) == []


def test_check_finds_an_item_too_close_to_a_zone():  # R4
    def find(*position):
        zone = Space((20, 0, 20), (10, 10, 10))
        return find_bin_problems(put((cube("a"), *position), blocked=[zone]))

    out = "is closer than its gap of 2 to the blocked zone at (20, 0, 20)"
    assert find(9, 0, 9) == [f"a at (9, 0, 9) {out}"]
    assert find(31, 9, 25) == [f"a at (31, 9, 25) {out}"]
    for position in ((8, 0, 9), (9, 0, 8), (32, 0, 20), (25, 10, 25)):
        assert find(*position) == []


def test_check_finds_an_item_too_close_to_another():  # R3 and R5
    low, high = cube("low", 1), cube("high", 4)
    near = "low at (10, 0, 10) and high at (23, 5, 10) are closer than 4"
    assert find_bin_problems(put((low, 10, 0, 10), (high, 23, 5, 10))) == [near]
    assert find_bin_problems(put((low, 10, 0, 10), (high, 24, 5, 10))) == []
    assert find_bin_problems(put((low, 10, 0, 10), (high, 15, 10, 15))) == []
    fixed = [Placement(low, (10, 0, 10))]
    assert find_bin_problems(put((high, 23, 5, 10), fixed=fixed)) == [near]
    both = [*fixed, Placement(high, (23, 5, 10))]
    plain = cube("plain", 0)
    assert find_bin_problems(put((plain, 40, 0, 40), fixed=both)) == []


def test_check_does_not_repeat_an_overlap():
    packed = put((cube("a"), 10, 0, 10), (cube("b"), 15, 0, 15))
    assert find_bin_problems(packed) == ["a at (10, 0, 10) overlaps b at (15, 0, 15)"]
    packed = put((cube("a"), -1, 0, 10))
    assert find_bin_problems(packed) == ["a at (-1, 0, 10) is out of the bin in width"]


def test_check_uses_exact_numbers():  # R11
    item = cube("a", 2)
    start = "13." + "9" * 40
    assert find_bin_problems(put((item, 2, 0, 2), (item, 2, 0, 14))) == []
    (found,) = find_bin_problems(put((item, 2, 0, 2), (item, 2, 0, start)))
    assert found.endswith("are closer than 2")


def test_the_check_agrees_with_the_cells():  # R11
    found = Counter()
    for seed in range(1500):
        rng = random.Random(seed)
        zone = Space((rng.randint(0, 4), 0, rng.randint(0, 4)), (2, 2, 2))
        things = [
            Placement(
                Item(name, 2, rng.randint(1, 2), 2, gap=rng.randint(0, 2)),
                (rng.randint(0, 5), rng.randint(0, 1), rng.randint(0, 5)),
            )
            for name in "fab"
        ]
        cells = [get_cells(p) for p in things]
        wide = [widen(c, int(p.item.gap)) for c, p in zip(cells, things, strict=True)]
        blocked = get_cells(zone)
        if cells[0] & blocked or any(
            cells[n] & cells[m] for n, m in ((0, 1), (0, 2), (1, 2))
        ):
            continue
        if any(c & blocked for c in cells):
            continue
        room = get_cells(Space((0, 0, 0), (7, 3, 7)))
        expected = Counter(
            pairs=sum(
                bool(wide[n] & cells[m] or cells[n] & wide[m])
                for n, m in ((0, 1), (0, 2), (1, 2))
            ),
            walls=sum(not w <= room for w in wide[1:]),
            zones=sum(bool(w & blocked) for w in wide[1:]),
        )
        bin = Bin("b", 7, 3, 7, fixed=things[:1], blocked=[zone])
        problems = find_bin_problems(PackedBin(bin, tuple(things[1:])))
        given = Counter(
            pairs=sum("are closer" in problem for problem in problems),
            walls=sum("to a wall" in problem for problem in problems),
            zones=sum("to the blocked" in problem for problem in problems),
        )
        assert given == expected, seed
        assert len(problems) == expected.total(), seed
        found["right"] += not problems
        found.update(given)
    assert min(found.values()) >= 20, found


# Against brute force


def make_case(seed):
    """Return a small case with gaps and with some of the other rules."""
    rng = random.Random(seed)
    has_rules = rng.random() < 0.5
    bins = []
    for n in range(rng.choice((1, 1, 2))):
        size = rng.randint(3, 6), rng.randint(1, 3), rng.randint(3, 5)
        if has_rules:
            size = rng.randint(3, 5), rng.randint(2, 3), rng.randint(2, 4)
        limit = rng.choice((None, None, rng.randint(2, 8)))
        bins.append(Bin(f"bin-{n}", *size, limit, cost=rng.choice((0, 1, 1, 2))))
    items = []
    for n in range(rng.randint(2, 3 if has_rules or len(bins) == 2 else 5)):
        if items and rng.random() < 0.3:
            items.append(items[-1])
            continue
        items.append(
            Item(
                f"item-{n}",
                *(rng.choice((1, 1, 2, 2, 3)) for _ in range(3)),
                weight=rng.randint(0, 3),
                rotations=rng.choice((tuple(Rotation), Rotation.WHD)),
                stackable=not has_rules or rng.random() < 0.8,
                max_weight_on_top=rng.choice((None, None, 1, 3)) if has_rules else None,
            )
        )
    support = Fraction(rng.choice((0, 1, 2)), 2) if has_rules else Fraction(0)
    if rng.random() < 0.6:
        bins = [fill_a_bit(rng, bin, has_rules, rng.random() < 0.5) for bin in bins]
    groups = {}
    if has_rules and rng.random() < 0.3:
        items, bins = add_stacks(rng, items, bins)
        groups["apart"] = rng.choice(((), (("x", "y"),)))
    items, bins = add_gaps(rng, items, bins)
    if rng.random() < 0.2:
        items = [replace_values(i, priority=rng.choice((1, 2, None))) for i in items]
    if rng.random() < 0.3:
        items, bins = add_doors(rng, items, bins)
    if rng.random() < 0.15:
        bins = add_balance(rng, bins)
    if rng.random() < 0.15:
        bins = add_axles(rng, bins)
    return items, bins, rng.choice(tuple(Goal)), support, groups


@pytest.mark.parametrize("start", range(5))
def test_it_agrees_with_brute_force(start):  # R2 to R6, R9 and R10
    found = Counter()
    for seed in range(start * 100, start * 100 + 100):
        best, proved = check_case(make_case(seed), seed)
        found["best"] += best
        found["proved"] += proved
    assert found["best"] >= 98
    assert found["proved"] >= 50


# Larger orders


@pytest.mark.parametrize("seed", range(6))
def test_a_large_order_follows_all_the_rules(seed):
    rng = random.Random(seed)
    door = rng.choice((None, *Door))
    kinds = [
        Item(
            f"kind {n}",
            *(rng.randint(15, 60) for _ in range(3)),
            rng.randint(1, 30),
            gap=rng.choice((0, 1, 2.5, 6)),
            stop=rng.randint(1, 3) if door else None,
            group=rng.choice((None, "a", "b")),
            only_on_top=rng.choice((None, None, ("a", "b"))),
            max_stack=rng.choice((None, 3)),
            priority=rng.choice((None, 1)),
        )
        for n in range(8)
    ]
    truck = Bin(
        "Truck",
        240,
        200,
        400,
        fixed=[Placement(Item("old", 50, 90, 50, 20, gap=4), (0, 0, 0))],
        shelves=[Shelf(120, 5)] if seed % 2 else [],
        blocked=[Space((200, 0, 0), (40, 60, 90))],
        door=door,
        balance=Balance(width=(0.4, 0.6)),
        axles=[Axle(20, 900), Axle(380, 900)] if seed % 3 else [],
    )
    items = [rng.choice(kinds) for _ in range(60)]
    support = 0.7 if seed < 4 else 0
    result = pack(items, [truck] * 3, min_support=support, even_weight=True)
    assert result.check() == []
    assert result.placed_volume > sum(item.volume for item in items) * Decimal("0.6")


def test_blocks_of_equal_items_with_a_gap():
    """5 x 4 x 6 cubes fill the bin to the limit."""
    bin = Bin("b", 62, 40, 74)
    result = pack([cube()] * 121, [bin], goal=Goal.FILL_BIN)
    assert len(result.unplaced) == 1
