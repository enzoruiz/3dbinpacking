"""Behavior of py3dbp 1.1.2 that must keep working."""

import random
from decimal import Decimal

import pytest
from packing_checker import find_problems

from py3dbp import Bin, Item, Packer


def pack(bins, items, **options):
    packer = Packer()
    for bin in bins:
        packer.add_bin(bin)
    for item in items:
        packer.add_item(item)
    packer.pack(**options)
    return packer


def names(items):
    return [item.name for item in items]


@pytest.mark.parametrize("bigger_first", [False, True])
def test_single_bin_placements_are_valid(bigger_first):
    rng = random.Random(1)
    for _ in range(100):
        bin = Bin("bin", *(rng.randint(5, 12) for _ in range(3)), 60)
        items = [
            Item(str(n), *(rng.randint(1, 6) for _ in range(3)), rng.randint(1, 8))
            for n in range(15)
        ]
        pack([bin], items, bigger_first=bigger_first)

        assert find_problems(bin) == []
        assert sorted(names(bin.items + bin.unfitted_items)) == sorted(names(items))


def test_distribute_items_places_each_item_once():
    rng = random.Random(2)
    for _ in range(50):
        bins = [Bin(str(n), 8, 8, 8, 100) for n in range(3)]
        items = [
            Item(str(n), *(rng.randint(1, 6) for _ in range(3)), 1) for n in range(20)
        ]
        packer = pack(bins, items, distribute_items=True)

        assert [find_problems(bin) for bin in bins] == [[], [], []]
        placed = names(item for bin in bins for item in bin.items)
        assert sorted(placed + names(packer.items)) == sorted(names(items))


def test_eight_cubes_fill_the_bin_and_the_rest_are_unfitted():
    bin = Bin("bin", 4, 4, 4, 10)
    pack([bin], [Item(str(n), 2, 2, 2, 1) for n in range(10)])

    assert (len(bin.items), len(bin.unfitted_items)) == (8, 2)
    assert find_problems(bin) == []


def test_weight_limit_is_inclusive():
    bin = Bin("bin", 10, 10, 10, 5)
    pack([bin], [Item("a", 1, 1, 1, 2), Item("b", 1, 1, 1, 3), Item("c", 1, 1, 1, 1)])

    assert names(bin.items) == ["a", "b"]
    assert names(bin.unfitted_items) == ["c"]
    assert bin.get_total_weight() == 5


@pytest.mark.parametrize(
    ("bigger_first", "order"), [(False, ["small", "big"]), (True, ["big", "small"])]
)
def test_bigger_first_sorts_bins_and_items(bigger_first, order):
    packer = pack(
        [Bin("big", 9, 9, 9, 9), Bin("small", 5, 5, 5, 9)],
        [Item("big", 2, 2, 2, 1), Item("small", 1, 1, 1, 1)],
        bigger_first=bigger_first,
    )

    assert names(packer.bins) == order
    assert names(packer.items) == order


def test_item_is_rotated_to_fit():
    bin = Bin("bin", 1, 2, 3, 10)
    item = Item("a", 3, 2, 1, 1)
    pack([bin], [item])

    assert names(bin.items) == ["a"]
    assert item.get_dimension() == [1, 2, 3]


def test_number_of_decimals_formats_input():
    bin = Bin("bin", 5, 5, 5, 5)
    item = Item("a", 1.26, 2, "3", 1)
    pack([bin], [item], number_of_decimals=1)

    assert [str(value) for value in item.get_dimension()] == ["1.3", "2.0", "3.0"]
    assert item.get_volume() == Decimal("7.8")


def test_string_output():
    bin = Bin("bin", 5, 5, 5, 5)
    item = Item("a", 1, 2, 3, 1)
    pack([bin], [item])

    assert bin.string() == "bin(5.000x5.000x5.000, max_weight:5.000) vol(125.000)"
    assert item.string() == (
        "a(1.000x2.000x3.000, weight: 1.000) pos([0, 0, 0]) rt(0) vol(6.000)"
    )
