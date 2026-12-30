"""The weight on each axle of a truck, when it leaves and after each stop."""

import json
import random
from collections import Counter

import pytest
from test_balance import compare_with_brute_force, make_order

from py3dbp import (
    Axle,
    Bin,
    Door,
    Goal,
    Item,
    PackedBin,
    Placement,
    Reason,
    find_bin_problems,
    pack,
)


def crate(name="crate", stop=None, weight=1000, **options):
    return Item(name, 100, 100, 100, weight, stop=stop, **options)


def truck(*axles, **options):
    return Bin("Truck", 100, 100, 600, axles=axles, **options)


def put(bin, *places):
    """Return the bin with crates at some places of the depth."""
    placements = tuple(Placement(item, (0, 0, z)) for item, z in places)
    return PackedBin(bin, placements)


# What the user gives


@pytest.mark.parametrize(
    ("make", "message"),
    [
        (
            lambda: Axle(0, 500, empty_load=501),
            "axle: empty_load is 501, over its max_load of 500",
        ),
        (lambda: Axle(0, -1), "axle: max_load cannot be negative, got -1"),
        (
            lambda: truck(Axle(0, 1)),
            "Truck: axles needs two of them, got 1. A group of axles counts as one, "
            "at its middle",
        ),
        (
            lambda: truck(Axle(0, 1), Axle(5, 1), Axle(6, 1)),
            "Truck: axles needs two of them, got 3. A group of axles counts as one, "
            "at its middle",
        ),
        (
            lambda: truck(Axle(5, 1), Axle(5, 2)),
            "Truck: the two axles are at 5. A group of axles counts as one, at its "
            "middle",
        ),
    ],
)
def test_axles_that_are_wrong(make, message):
    with pytest.raises(ValueError) as error:
        make()
    assert str(error.value) == message


def test_an_axle_that_is_not_one():
    with pytest.raises(TypeError) as error:
        truck(0, 500)
    assert str(error.value) == "Truck: axles needs Axle objects, got 0"


def test_they_are_optional():
    packed = put(truck(), (crate(), 0))
    assert packed.bin.axles == ()
    assert packed.axle_loads == ()


# The examples of the issue


def test_e1_and_e2_what_each_axle_holds():
    bin = truck(Axle(0, 5000), Axle(500, 5000))
    assert put(bin, (crate(), 0)).axle_loads == (900, 100)
    bin = truck(Axle(0, 5000, empty_load=300), Axle(500, 5000))
    assert put(bin, (crate(), 0)).axle_loads == (1200, 100)
    bin = truck(Axle(500, 5000), Axle(0, 5000), fixed=[Placement(crate(), (0, 0, 500))])
    assert put(bin, (crate(), 0)).axle_loads == (1200, 800)


def test_e3_it_goes_where_both_can_hold_it():
    result = pack([crate()], [truck(Axle(0, 600), Axle(500, 600))])
    assert 150 <= result.bins[0].placements[0].position[2] <= 250
    assert result.is_optimal


def test_e4_too_heavy_for_both_together():
    result = pack([crate()], [truck(Axle(0, 400), Axle(500, 400))])
    assert result.unplaced_reasons == {crate(): Reason.TOO_HEAVY}
    assert result.is_optimal


def test_e5_an_axle_in_the_air():
    bin = truck(Axle(0, 5000), Axle(300, 5000))
    assert find_bin_problems(put(bin, (crate(), 500))) == [
        "the axle at 0 is in the air: it would hold -833.333"
    ]


def test_e6_an_axle_that_is_wrong_only_after_a_stop():
    bin = truck(Axle(0, 500), Axle(400, 2000), door=Door.FRONT)
    packed = put(bin, (crate("later", 2), 50), (crate("first", 1), 500))
    assert packed.axle_loads == (375, 1625)
    assert find_bin_problems(packed) == [
        "after stop 1, the axle at 0 holds 750, more than its limit of 500"
    ]
    result = pack([crate("later", 2), crate("first", 1)], [bin])
    assert result.is_complete


# More cases


def test_an_axle_can_be_out_of_the_bin():
    result = pack([crate()], [truck(Axle(-100, 300), Axle(700, 900))])
    first, second = result.bins[0].axle_loads
    assert first <= 300
    assert second <= 900
    assert result.is_optimal


def test_the_reason_when_only_the_axles_leave_it_out():
    light, strong = Axle(0, 100), Axle(500, 5000)
    bin = truck(light, strong, blocked=[])
    bin = Bin("Short", 100, 100, 100, axles=(light, strong))
    assert pack([crate()], [bin]).unplaced_reasons == {crate(): Reason.BALANCE}


def test_what_is_fixed_is_left_after_the_last_stop():
    """Alone, it is in the air. So nothing with a stop can go in."""
    fixed = [Placement(crate("fixed"), (0, 0, 500))]
    axles = Axle(0, 5000), Axle(300, 5000)
    bin = truck(*axles, fixed=fixed, door=Door.LEFT)
    result = pack([crate("new", weight=9000 / 10)], [bin])
    assert result.check() == []
    assert not pack([crate("new", 1)], [bin]).bins
    assert find_bin_problems(put(bin, (crate("new", 1), 0))) == [
        "after stop 1, the axle at 0 is in the air: it would hold -833.333"
    ]


def test_check_finds_an_axle_over_its_limit():
    bin = truck(Axle(0, 850), Axle(500, 90))
    assert find_bin_problems(put(bin, (crate(), 0))) == [
        "the axle at 0 holds 900, more than its limit of 850",
        "the axle at 500 holds 100, more than its limit of 90",
    ]


def test_bins_that_differ_only_in_the_axles():
    weak = truck(Axle(0, 100), Axle(500, 100))
    strong = truck(Axle(0, 900), Axle(500, 900))
    result = pack([crate()], [weak, strong])
    assert [packed.bin for packed in result.bins] == [strong]


def test_to_dict_has_the_axles_and_their_loads():
    bin = truck(Axle(0, 5000, empty_load=300), Axle(500, 5000))
    plain = json.loads(json.dumps(put(bin, (crate(), 0)).to_dict()))
    assert plain["axle_loads"] == [1200, 100]
    assert plain["axles"] == [
        {"position": 0, "max_load": 5000, "empty_load": 300},
        {"position": 500, "max_load": 5000, "empty_load": 0},
    ]


# Against brute force


def test_it_agrees_with_brute_force():
    found = Counter()
    for seed in range(120):
        found += compare_with_brute_force(seed, with_axles=True)
    assert found["worse"] <= 3
    assert found["limits"] >= 80
    assert found["harder"] >= 10


@pytest.mark.parametrize("seed", range(4))
def test_a_truck_with_stops(seed):
    items = [
        Item(item.name, *item.size, item.weight, stop=1 + n % 3)
        for n, item in enumerate(make_order(random.Random(seed), 60))
    ]
    total = sum(item.weight for item in items)
    axles = Axle(-60, 3000 + total / 2, empty_load=3000), Axle(450, total)
    bin = Bin("Truck", 240, 240, 600, axles=axles, door=Door.FRONT)
    result = pack(items, [bin], goal=Goal.FILL_BIN, min_support=0.8)
    assert result.check() == []
    assert result.is_complete or result.bins[0].volume_usage > 0.6
