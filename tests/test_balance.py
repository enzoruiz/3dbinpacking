"""Where the weight of a bin is: its center of gravity."""

import json
import random
from collections import Counter
from fractions import Fraction

import pytest
from brute_force import (
    add_axles,
    add_balance,
    add_doors,
    fill_a_bit,
    make_random_case,
    replace_values,
    solve,
)

from py3dbp import (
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
    find_bin_problems,
    pack,
)


def cube(name, weight=1, stop=None, **options):
    return Item(name, 10, 10, 10, weight, stop=stop, **options)


def find(result):
    """Return the place of each item in the depth, by its name."""
    return {p.item.name: p.position[2] for b in result.bins for p in b.placements}


# What the user gives


@pytest.mark.parametrize(
    ("limits", "message"),
    [
        ({}, "balance: it needs a limit for the width or the depth"),
        (
            {"depth": (0.6, 0.4)},
            "balance: depth goes from the lowest to the highest number, got (0.6, 0.4)",
        ),
        ({"width": (0, 1.5)}, "balance: width goes from 0 to 1, got 1.5"),
        ({"width": (-0.1, 1)}, "balance: width cannot be negative, got -0.1"),
        ({"depth": (0.5,)}, "balance: depth needs two numbers, got 1"),
    ],
)
def test_limits_that_are_wrong(limits, message):
    with pytest.raises(ValueError) as error:
        Balance(**limits)
    assert str(error.value) == message


def test_a_balance_that_is_not_one():
    with pytest.raises(TypeError) as error:
        Bin("Truck", 1, 1, 1, balance=(0.4, 0.6))
    assert str(error.value) == "Truck: balance must be a Balance, got (0.4, 0.6)"


def test_it_is_optional():
    assert Bin("Truck", 1, 1, 1).balance is None
    assert Balance(depth=(0, "0.5")) == Balance(depth=[0, 0.5])
    assert Balance(depth=(0, 1)).width is None


# The examples of the issue


def test_e1_the_center_of_gravity():
    placements = (
        Placement(cube("a", 3), (0, 0, 0)),
        Placement(cube("b", 1), (0, 0, 10)),
    )
    assert PackedBin(Bin("b", 10, 10, 20), placements).center_of_gravity == (5, 5, 7.5)
    fixed = PackedBin(Bin("b", 10, 10, 20, fixed=placements[:1]), placements[1:])
    assert fixed.center_of_gravity == (5, 5, 7.5)
    light = PackedBin(Bin("b", 10, 10, 20), (Placement(cube("c", 0), (0, 0, 0)),))
    assert light.center_of_gravity is None


def test_e2_an_item_that_is_alone_goes_to_the_middle():
    result = pack(
        [cube("c")], [Bin("b", 10, 10, 40, balance=Balance(depth=(0.4, 0.6)))]
    )
    assert 11 <= find(result)["c"] <= 19
    assert result.is_optimal


def test_e3_the_heavy_one_changes_its_place():
    bin = Bin("b", 10, 10, 20, balance=Balance(depth=(0.5, 1)))
    result = pack([cube("heavy", 3), cube("light", 1)], [bin])
    assert find(result) == {"heavy": 10, "light": 0}


def test_e4_the_stops_do_not_let_it():
    bin = Bin("b", 10, 10, 20, door=Door.FRONT, balance=Balance(depth=(0.5, 1)))
    result = pack([cube("heavy", 3, 2), cube("light", 1, 1)], [bin])
    assert len(result.unplaced) == 1
    assert set(result.unplaced_reasons.values()) <= {Reason.BALANCE, Reason.NO_ROOM}
    assert not result.is_optimal


def test_e5_the_new_ones_correct_the_fixed_ones():
    bin = Bin(
        "b",
        10,
        10,
        20,
        fixed=[Placement(cube("fixed", 2), (0, 0, 0))],
        balance=Balance(depth=(0.4, 0.6)),
    )
    assert find(pack([cube("new", 2)], [bin])) == {"new": 10}


# More cases


def test_the_center_can_be_exactly_at_the_limit():
    bin = Bin("b", 10, 10, 25, balance=Balance(depth=(0.5, 0.5)))
    assert find(pack([cube("c")], [bin])) == {"c": 7.5}


def test_a_place_that_no_item_can_reach():
    bin = Bin("b", 10, 10, 20, balance=Balance(depth=(0.9, 1)))
    result = pack([cube("c")], [bin])
    assert result.unplaced_reasons == {cube("c"): Reason.BALANCE}
    assert not result.is_optimal


def test_a_bin_that_is_full_and_has_a_limit():
    bin = Bin("b", 10, 10, 20, balance=Balance(depth=(0.4, 0.6)))
    result = pack([cube(str(n)) for n in range(3)], [bin])
    assert list(result.unplaced_reasons.values()) == [Reason.NO_ROOM]


def test_bins_that_differ_only_in_the_limit():
    bins = [
        Bin("b", 10, 10, 20, balance=Balance(depth=d)) for d in ((0, 0.4), (0.6, 1))
    ]
    result = pack([cube(str(n)) for n in range(2)], bins)
    depths = [b.center_of_gravity[2] for b in result.bins]
    assert result.is_complete  # two equal ones in one bin are always in the middle
    assert depths[0] <= 8
    assert depths[1] >= 12


def test_items_of_the_same_size_are_exchanged():
    """No cut goes between them all, because of the long one on top."""
    items = [
        cube("light", 1, rotations=Rotation.WHD),
        cube("heavy", 9, rotations=Rotation.WHD),
        Item("long", 20, 10, 10, 0, rotations=Rotation.WHD),
    ]
    for limits in ((0, 0.4), (0.6, 1)):
        bin = Bin("b", 20, 20, 10, balance=Balance(width=limits))
        assert pack(items, [bin], min_support=1).is_complete


def test_check_finds_a_center_out_of_its_limits():
    out = "its center of gravity is at"
    light, heavy = cube("light", 1), cube("heavy", 3)
    both = Balance(width=(0, 0.45), depth=(0.5, 1))
    bin = Bin("b", 10, 10, 20, balance=both)
    placements = (Placement(heavy, (0, 0, 0)), Placement(light, (0, 0, 10)))
    assert find_bin_problems(PackedBin(bin, placements)) == [
        f"{out} 0.5 of the width, out of the limits of 0 and 0.45",
        f"{out} 0.375 of the depth, out of the limits of 0.5 and 1",
    ]


def test_to_dict_has_the_center_and_the_limits():
    bin = Bin("b", 10, 10, 20, balance=Balance(depth=(0.5, 1)))
    result = pack([cube("heavy", 3), cube("light", 1)], [bin])
    plain = json.loads(json.dumps(result.to_dict()))["bins"][0]
    assert plain["balance"] == {"width": None, "depth": [0.5, 1]}
    assert plain["center_of_gravity"] == [5, 5, 12.5]
    empty = PackedBin(Bin("b", 1, 1, 1), ()).to_dict()
    assert empty["balance"] is None
    assert empty["center_of_gravity"] is None


# Against brute force


def make_case(seed, with_axles):
    """Return a tiny problem. One of each two has physical rules."""
    rng = random.Random(seed)
    with_rules = seed % 2 == 1
    items, bins, goal, support = make_random_case(rng, with_rules)
    if rng.random() < 0.5:
        bins = [fill_a_bit(rng, bin, with_rules, rng.random() < 0.6) for bin in bins]
    if rng.random() < (0.7 if with_axles else 0.4):
        items, bins = add_doors(rng, items, bins)
    if with_axles:
        bins = add_axles(rng, bins)
        if rng.random() < 0.2:
            bins = add_balance(rng, bins)
    else:
        bins = add_balance(rng, bins)
    # With more, brute force has too many places to look at.
    return items[: 3 if with_axles else 4], bins, goal, support


def compare_with_brute_force(seed, with_axles=False):
    """Check one case. Brute force only looks at whole positions, so it can lose."""
    items, bins, goal, support = make_case(seed, with_axles)
    costs = solve(items, bins, goal, support)
    best = max(costs), costs[max(costs)]

    result = pack(items, bins, goal=goal, min_support=float(support))
    assert result.check() == [], seed
    volume, cost = result.placed_volume, result.cost
    assert result.volume_bound >= best[0], seed
    lowest = min((c for v, c in costs.items() if v >= volume), default=None)
    if lowest is not None:
        assert result.cost_bound <= lowest, seed

    free = [replace_values(bin, balance=None, axles=()) for bin in bins]
    return Counter(
        cases=1,
        worse=(volume, -cost) < (best[0], -best[1]),
        proved=result.is_optimal,
        limits=any(bin.balance is not None or bin.axles for bin in bins),
        harder=max(solve(items, free, goal, support)) > best[0],
    )


def test_it_agrees_with_brute_force():
    found = Counter()
    for seed in range(250):
        found += compare_with_brute_force(seed)
    assert found["worse"] <= 3
    assert found["limits"] >= 170
    assert found["harder"] >= 5


# Larger loads


def make_order(rng, count):
    kinds = [
        ([rng.randint(30, 120) for _ in range(3)], rng.randint(5, 60)) for _ in range(8)
    ]
    chosen = [rng.randrange(len(kinds)) for _ in range(count)]
    return [Item(f"kind {n}", *kinds[n][0], kinds[n][1]) for n in chosen]


@pytest.mark.parametrize("seed", range(4))
def test_a_truck_with_limits(seed):
    rng = random.Random(seed)
    truck = {
        "balance": Balance(width=(0.48, 0.52), depth=(0.48, 0.52)),
        "door": rng.choice((None, Door.FRONT)),
    }
    if seed % 2:
        truck["blocked"] = [Space((0, 0, 0), (40, 40, 100))]
        truck["shelves"] = [Shelf(120, 5)]
    items = make_order(rng, 40)
    result = pack(items, [Bin("Truck", 240, 240, 600, **truck)], goal=Goal.FILL_BIN)
    assert result.check() == []
    assert result.is_complete or result.bins[0].volume_usage > 0.5


def test_what_goes_together_goes_out_together():
    items = [cube("heavy", 9, group="a"), cube("light", 1, group="a"), cube("b", 1)]
    bin = Bin("b", 10, 10, 30, balance=Balance(depth=(0, 0.17)))
    result = pack(items, [bin], together=["a"])
    assert result.check() == []
    assert Fraction(result.placed_volume) == 1000
