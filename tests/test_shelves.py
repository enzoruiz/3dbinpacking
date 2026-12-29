"""Shelves and blocked zones: the model, the check, and pack() around them."""

import json
from dataclasses import FrozenInstanceError
from decimal import Decimal

import pytest

from py3dbp import (
    Bin,
    Item,
    PackedBin,
    Placement,
    Rotation,
    Shelf,
    Space,
    find_bin_problems,
    pack,
)

SHELF = Shelf(98, 2)


def slab(name, height, weight=0, **options):
    """Return an item as wide and as deep as the bin of the examples."""
    return Item(name, 100, height, 100, weight, rotations=Rotation.WHD, **options)


def make_bin(*shelves, **options):
    return Bin("bin", 100, 200, 100, shelves=shelves, **options)


def find(result):
    return [
        tuple(map(float, p.position))
        for packed in result.bins
        for p in packed.placements
    ]


# The model


def test_shelves_and_zones_accept_any_number_and_never_change():
    shelf = Shelf(0.5, "0.1", 3)
    assert (shelf.height, shelf.thickness) == (Decimal("0.5"), Decimal("0.1"))
    assert (shelf.max_weight, Shelf(1, 1).max_weight) == (3, None)
    zone = Space([0, "0.5", 1], (1, 0.2, 3))
    assert zone == Space((Decimal(0), Decimal("0.5"), Decimal(1)), (1, "0.2", 3))
    bin = Bin("bin", 9, 9, 9, shelves=iter([shelf]), blocked=iter([zone]))
    assert (bin.shelves, bin.blocked) == ((shelf,), (zone,))
    assert (Bin("bin", 9, 9, 9).shelves, Bin("bin", 9, 9, 9).blocked) == ((), ())
    assert len({bin, Bin("bin", 9, 9, 9, shelves=[shelf], blocked=[zone])}) == 1
    with pytest.raises(FrozenInstanceError):
        shelf.height = 3


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ((-1, 1), "shelf: height cannot be negative"),
        ((1, 0), "shelf: thickness must be greater than 0"),
        ((1, 1, -1), "shelf: max_weight cannot be negative"),
    ],
)
def test_a_shelf_needs_normal_numbers(values, message):
    with pytest.raises(ValueError, match=message):
        Shelf(*values)


@pytest.mark.parametrize(
    ("position", "size", "message"),
    [
        ((0, 0), (1, 1, 1), "space: position needs three numbers"),
        ((0, 0, 0), (1, 1), "space: size needs three numbers"),
        ((0, 0, 0), (1, 0, 1), "space: size must be greater than 0"),
    ],
)
def test_a_zone_needs_normal_numbers(position, size, message):
    with pytest.raises(ValueError, match=message):
        Space(position, size)


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"shelves": [Shelf(199, 2)]}, "the shelf at 199 is out of the bin"),
        (
            {"shelves": [Shelf(50, 10), Shelf(59, 5)]},
            "the shelf at 59 overlaps the one at 50",
        ),
        (
            {"shelves": [SHELF], "fixed": [Placement(slab("a", 99), (0, 0, 0))]},
            "a at (0, 0, 0) overlaps the shelf at 98",
        ),
        (
            {
                "shelves": [Shelf(98, 2, 5)],
                "fixed": [Placement(slab("a", 9, 6), (0, 100, 0))],
            },
            "the shelf at 98 holds more weight than its limit of 5",
        ),
        (
            {"blocked": [Space((50, 0, 0), (51, 1, 1))]},
            "the blocked zone at (50, 0, 0) is out of the bin",
        ),
        (
            {"blocked": [Space((-1, 0, 0), (5, 1, 1))]},
            "the blocked zone at (-1, 0, 0) is out of the bin",
        ),
        (
            {
                "blocked": [Space((0, 5, 0), (5, 9, 9))],
                "fixed": [Placement(slab("a", 9), (0, 0, 0))],
            },
            "a at (0, 0, 0) is in the blocked zone at (0, 5, 0)",
        ),
    ],
)
def test_each_mistake_in_a_bin_has_its_message(options, message):
    with pytest.raises(ValueError) as error:
        Bin("bin", 100, 200, 100, **options)
    assert str(error.value) == f"bin: {message}"


@pytest.mark.parametrize("name", ["shelves", "blocked"])
def test_a_bin_needs_the_right_objects(name):
    with pytest.raises(TypeError, match=f"bin: {name} needs"):
        Bin("bin", 9, 9, 9, **{name: [3]})


def test_a_zone_can_overlap_a_shelf_and_another_zone():
    zones = [Space((0, 0, 0), (50, 200, 9)), Space((0, 0, 0), (9, 200, 50))]
    assert make_bin(SHELF, blocked=zones).blocked == tuple(zones)


# The check, with positions made by hand


def check(bin, *placed, support=0):
    placements = tuple(Placement(item, position) for item, position in placed)
    return find_bin_problems(PackedBin(bin, placements), support)


def test_an_item_that_crosses_a_shelf():
    assert check(make_bin(SHELF), (slab("a", 99), (0, 0, 0))) == [
        "a at (0, 0, 0) overlaps the shelf at 98"
    ]
    assert check(make_bin(SHELF), (slab("a", 98), (0, 0, 0))) == []


def test_an_item_in_a_blocked_zone():
    bin = make_bin(blocked=[Space((0, 90, 0), (1, 1, 1))])
    assert check(bin, (slab("a", 91), (0, 0, 0))) == [
        "a at (0, 0, 0) is in the blocked zone at (0, 90, 0)"
    ]
    assert check(bin, (slab("a", 90), (0, 0, 0))) == []


def test_a_shelf_supports_like_the_floor():
    assert check(make_bin(SHELF), (slab("a", 9), (0, 100, 0)), support=1) == []
    assert check(make_bin(SHELF), (slab("a", 9), (0, 101, 0)), support=1) == [
        "a at (0, 101, 0) has less support than 1.0"
    ]


def test_a_blocked_zone_supports_nothing():
    bin = make_bin(blocked=[Space((0, 0, 0), (100, 50, 100))])
    assert check(bin, (slab("a", 9), (0, 50, 0)), support=1) == [
        "a at (0, 50, 0) has less support than 1.0"
    ]


def test_what_is_over_a_shelf_is_not_above_the_items_under_it():
    vase = slab("vase", 98, stackable=False)
    weak = slab("weak", 98, max_weight_on_top=0)
    heavy = slab("heavy", 9, 50)
    for low in (vase, weak):
        assert check(make_bin(SHELF), (low, (0, 0, 0)), (heavy, (0, 100, 0))) == []

    low_vase = slab("vase", 8, stackable=False)
    assert check(make_bin(SHELF), (low_vase, (0, 0, 0)), (heavy, (0, 50, 0))) == [
        "heavy at (0, 50, 0) is above vase at (0, 0, 0), which is not stackable"
    ]


def test_each_shelf_holds_only_what_is_until_the_next_one():
    bin = make_bin(Shelf(150, 5, 4), Shelf(50, 5, 6))
    low, middle, high = (0, 0, 0), (0, 55, 0), (0, 155, 0)
    assert check(bin, (slab("a", 9, 9), low), (slab("b", 9, 6), middle)) == []
    assert check(
        bin,
        (slab("b", 9, 4), middle),
        (slab("c", 9, 3), (0, 64, 0)),
        (slab("d", 9, 4), high),
    ) == ["the shelf at 50 holds more weight than its limit of 6"]


def test_empty_spaces_leave_out_shelves_and_zones():
    bin = make_bin(SHELF, blocked=[Space((0, 0, 0), (50, 200, 100))])
    packed = PackedBin(bin, (Placement(Item("a", 50, 98, 100), (50, 0, 0)),))
    assert packed.empty_spaces() == (Space((50, 100, 0), (50, 100, 100)),)
    assert packed.volume_usage == 0.245


def test_the_plain_values_have_shelves_and_zones():
    bin = make_bin(Shelf(98, 2, 5), blocked=[Space((0, 0, 0), (50, 20, 10))])
    plain = json.loads(json.dumps(PackedBin(bin, ()).to_dict()))
    assert plain["shelves"] == [{"height": 98, "thickness": 2, "max_weight": 5}]
    assert plain["blocked"] == [{"position": [0, 0, 0], "size": [50, 20, 10]}]


# pack()


def test_items_go_under_and_over_a_shelf():
    items = [slab("a", 99), slab("b", 99)]
    result = pack(items, [make_bin(SHELF)])
    assert find(result) == [(0, 100, 0)]
    assert len(result.unplaced) == 1
    assert result.is_optimal


def test_two_fragile_items_with_a_shelf_between():
    items = [slab("vase", 90, stackable=False)] * 2
    assert pack(items, [make_bin(SHELF)]).is_complete
    assert len(pack(items, [make_bin()]).unplaced) == 1


@pytest.mark.parametrize("fixed", [0, 2])
def test_the_limit_of_a_shelf(fixed):
    inside = [Placement(Item("in", 1, 1, 1, fixed), (0, 199, 0))] if fixed else []
    bin = make_bin(Shelf(98, 2, 5 + fixed), fixed=inside)
    result = pack([slab("a", 99, 6)], [bin])
    assert result.unplaced
    assert result.is_optimal
    small = [Item("b", 50, 40, 50, 3)] * 2
    assert pack(small, [bin]).is_complete


def test_the_weight_on_a_shelf_counts_for_the_bin():
    bin = Bin("bin", 100, 200, 100, 9, shelves=[SHELF])
    result = pack([slab("a", 98, 5), slab("b", 100, 5)], [bin])
    assert len(result.unplaced) == 1


def test_an_item_on_a_shelf_has_support():
    result = pack([slab("a", 99)], [make_bin(SHELF)], min_support=1)
    assert find(result) == [(0, 100, 0)]


def test_items_go_beside_a_blocked_zone_and_not_on_it():
    side = make_bin(blocked=[Space((0, 0, 0), (50, 200, 100))])
    items = [Item("a", 50, 200, 100, rotations=Rotation.WHD)] * 2
    result = pack(items, [side])
    assert find(result) == [(50, 0, 0)]
    assert result.is_optimal

    low = make_bin(blocked=[Space((0, 0, 0), (100, 50, 100))])
    assert pack([slab("a", 100)], [low]).is_complete
    assert pack([slab("a", 100)], [low], min_support=1).unplaced


def test_a_container_with_shelves_and_room_to_walk():
    # The case of issue #38.
    container = Bin(
        "Container",
        240,
        240,
        600,
        shelves=[Shelf(height=120, thickness=3, max_weight=500)],
        blocked=[Space((90, 0, 0), (60, 240, 600))],
    )
    boxes = [Item("box", 40, 50, 60, 8)] * 150
    result = pack(boxes, [container], min_support=0.8)
    placements = result.bins[0].placements
    assert result.is_valid
    assert sum(p.item.weight for p in placements if p.position[1] >= 123) <= 500
    assert all(
        p.position[0] + p.size[0] <= 90 or p.position[0] >= 150 for p in placements
    )
    assert len(placements) > 100
