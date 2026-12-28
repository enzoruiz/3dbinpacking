"""Choosing rotations and packing order."""

import random

import pytest
from packing_checker import find_problems

from py3dbp import Bin, Item, Packer, RotationType


def pack(bins, items, **options):
    packer = Packer()
    packer.bins = list(bins)
    packer.items = list(items)
    packer.pack(**options)
    return packer


def names(things):
    return [thing.name for thing in things]


def test_all_rotations_are_allowed_by_default():
    assert Item("a", 1, 2, 3, 1).allowed_rotations == RotationType.ALL


@pytest.mark.parametrize("rotation", RotationType.ALL)
def test_only_the_allowed_rotation_is_used(rotation):
    item = Item("a", 1, 2, 3, 1, allowed_rotations=[rotation])
    bin = Bin("bin", 3, 3, 3, 9)
    pack([bin], [item])

    assert names(bin.items) == ["a"]
    assert item.rotation_type == rotation


def test_item_that_needs_a_forbidden_rotation_does_not_fit():
    bin = Bin("bin", 1, 2, 3, 9)
    fixed = Item("fixed", 3, 2, 1, 1, allowed_rotations=[RotationType.RT_WHD])
    pack([bin], [fixed])
    assert names(bin.unfitted_items) == ["fixed"]

    pack([bin], [Item("free", 3, 2, 1, 1)])
    assert names(bin.items) == ["free"]


def test_upright_items_keep_their_height():
    rng = random.Random(6)
    turned = 0
    for _ in range(50):
        bins = [Bin(str(n), 8, 8, 8, 99) for n in range(2)]
        items = [
            Item(
                str(n),
                *(rng.randint(1, 6) for _ in range(3)),
                1,
                allowed_rotations=RotationType.UPRIGHT,
            )
            for n in range(10)
        ]
        pack(bins, items)
        for bin in bins:
            assert find_problems(bin) == []
            for item in bin.items:
                assert item.get_dimension()[1] == item.height
                turned += item.rotation_type != RotationType.RT_WHD
    assert turned


@pytest.mark.parametrize("rotations", [[], [6], [-1], ["RT_WHD"], [0, 9]])
def test_unknown_rotations_are_rejected(rotations):
    with pytest.raises(ValueError, match="allowed_rotations"):
        Item("a", 1, 2, 3, 1, allowed_rotations=rotations)


def test_changing_the_rotations_of_one_item_does_not_affect_others():
    Item("a", 1, 2, 3, 1).allowed_rotations.remove(RotationType.RT_WHD)

    assert Item("b", 1, 2, 3, 1).allowed_rotations == RotationType.ALL
    assert len(RotationType.ALL) == 6


def sample():
    bins = [
        Bin(name, size, size, size, 99) for name, size in (("M", 5), ("L", 6), ("S", 4))
    ]
    items = [Item(name, size, 1, 1, 1) for name, size in (("m", 2), ("l", 3), ("s", 1))]
    return bins, items


SMALLER, BIGGER, UNCHANGED = "smaller_first", "bigger_first", "unchanged"


@pytest.mark.parametrize(
    ("options", "bins", "items"),
    [
        ({}, "SML", "sml"),
        ({"bigger_first": True}, "LMS", "lms"),
        ({"bin_order": BIGGER}, "LMS", "sml"),
        ({"item_order": BIGGER}, "SML", "lms"),
        ({"bigger_first": True, "bin_order": SMALLER}, "SML", "lms"),
        ({"bigger_first": True, "item_order": SMALLER}, "LMS", "sml"),
        ({"bin_order": UNCHANGED}, "MLS", "sml"),
        ({"bin_order": UNCHANGED, "item_order": UNCHANGED}, "MLS", "mls"),
    ],
)
def test_bins_and_items_have_their_own_order(options, bins, items):
    packer = pack(*sample(), **options)
    assert "".join(names(packer.bins)) == bins
    assert "".join(names(packer.items)) == items
    assert "".join(names(packer.bins[0].items)) == items

    packer = pack(*sample(), distribute_items=True, **options)
    assert "".join(names(packer.bins)) == bins
    assert "".join(names(packer.bins[0].items)) == items


@pytest.mark.parametrize("option", ["bin_order", "item_order"])
def test_unknown_order_is_rejected_without_changing_anything(option):
    packer = pack(*sample())
    before = [names(bin.items) for bin in packer.bins]

    with pytest.raises(ValueError, match=option):
        packer.pack(**{option: "random"})

    assert [names(bin.items) for bin in packer.bins] == before


@pytest.mark.parametrize("distribute_items", [False, True])
def test_unchanged_uses_a_list_reordered_after_distributing(distribute_items):
    _, items = sample()
    bin = Bin("bin", 9, 9, 9, 99)
    packer = pack([bin], items, distribute_items=True)
    packer.items = list(items)
    packer.pack(distribute_items=distribute_items, item_order=UNCHANGED)

    assert "".join(names(bin.items)) == "mls"


def test_unchanged_uses_the_new_order_of_the_leftovers():
    bin = Bin("bin", 1, 1, 1, 9)
    items = [Item(name, 1, 1, 1, 1) for name in "abc"]
    packer = pack([bin], items, distribute_items=True, item_order=UNCHANGED)
    bin.items = []
    packer.items.reverse()
    packer.pack(distribute_items=True, item_order=UNCHANGED)

    assert (names(bin.items), names(packer.items)) == (["c"], ["b"])


def test_unchanged_repeats_the_same_distribution():
    bins, items = sample()
    options = {"distribute_items": True, "item_order": UNCHANGED}
    packer = pack(
        bins, [*items, Item("huge", 9, 9, 9, 1), Item("x", 1, 1, 1, 1)], **options
    )
    first = [names(bin.items) for bin in packer.bins], names(packer.items)
    packer.pack(**options)

    assert ([names(bin.items) for bin in packer.bins], names(packer.items)) == first


@pytest.mark.parametrize("options", [{}, {"item_order": UNCHANGED}])
def test_dropping_a_leftover_does_not_change_the_order(options):
    bin, huge = Bin("bin", 2, 1, 1, 9), Item("huge", 1, 1, 1, 99)
    a, b, c = (Item(name, 1, 1, 1, 1) for name in "abc")
    packer = pack([bin], [a, huge, b, c], distribute_items=True, **options)
    packer.items.remove(huge)
    packer.pack(distribute_items=True, **options)

    assert (bin.items, packer.items) == ([a, b], [c])


@pytest.mark.parametrize(
    ("position", "expected"), [(0, "xabcd"), (1, "abcxd"), (2, "abcdx")]
)
def test_unchanged_keeps_new_items_where_the_caller_put_them(position, expected):
    bin = Bin("bin", 2, 1, 1, 9)
    items = [Item(name, 1, 1, 1, 1) for name in "abcd"]
    options = {"distribute_items": True, "item_order": UNCHANGED}
    packer = pack([bin], items, **options)
    packer.items.insert(position, Item("x", 1, 1, 1, 1))
    packer.pack(**options)

    assert "".join(names(bin.items + packer.items)) == expected
