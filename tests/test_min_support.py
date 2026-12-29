"""Keeping items from floating with min_support."""

import random

import pytest
from packing_checker import find_problems, get_support

from py3dbp import Bin, Item, Packer, RotationType


def pack(bins, items, **options):
    packer = Packer()
    packer.bins = list(bins)
    packer.items = list(items)
    packer.pack(item_order="unchanged", **options)
    return packer


def fixed(name, width, height, depth, weight=1):
    return Item(name, width, height, depth, weight, [RotationType.RT_WHD])


def names(items):
    return [item.name for item in items]


def test_items_can_float_by_default():
    bin = Bin("bin", 4, 4, 1, 9)
    pack([bin], [fixed("small", 1, 1, 1), fixed("long", 4, 1, 1)])

    assert names(bin.items) == ["small", "long"]
    assert get_support(bin, bin.items[1]) == 0.25


@pytest.mark.parametrize(
    ("min_support", "fitted"),
    [(0, True), (0.5, True), ("0.75", True), (0.751, False), (1, False)],
)
def test_the_limit_is_the_supported_part_of_the_base(min_support, fitted):
    bin = Bin("bin", 4, 2, 1, 9)
    pack(
        [bin], [fixed("base", 3, 1, 1), fixed("top", 4, 1, 1)], min_support=min_support
    )

    assert names(bin.items) == (["base", "top"] if fitted else ["base"])
    assert names(bin.unfitted_items) == ([] if fitted else ["top"])


def test_several_items_can_share_the_support():
    bin = Bin("bin", 4, 2, 2, 9)
    for n, (x, z) in enumerate([(0, 0), (2, 0), (0, 1), (2, 1)]):
        assert bin.put_item(fixed(str(n), 2, 1, 1), [x, 0, z])
    pack([bin], [fixed("top", 4, 1, 2)], min_support=1)

    assert names(bin.items) == ["0", "1", "2", "3", "top"]
    assert find_problems(bin, min_support=1) == []


def test_items_at_another_height_do_not_support():
    bin = Bin("bin", 4, 3, 1, 9)
    pack(
        [bin],
        [fixed("tall", 2, 2, 1), fixed("low", 2, 1, 1), fixed("top", 4, 1, 1)],
        min_support=0.6,
    )

    assert names(bin.items) == ["tall", "low"]


def test_another_rotation_is_tried_when_the_first_has_no_support():
    bin = Bin("bin", 3, 4, 1, 9)
    top = Item("top", 3, 1, 1, 1)
    pack([bin], [fixed("base", 1, 1, 1), fixed("wall", 2, 0.5, 1), top], min_support=1)

    assert top in bin.items
    assert get_support(bin, top) == 1


@pytest.mark.parametrize("distribute_items", [False, True])
@pytest.mark.parametrize("bigger_first", [False, True])
@pytest.mark.parametrize("min_support", [0.3, 0.8, 1])
def test_random_results_are_supported(min_support, bigger_first, distribute_items):
    rng = random.Random(24)
    stacked = 0
    for _ in range(20):
        packer = Packer()
        packer.bins = [Bin(str(n), 8.5, 8.1, 8, 99) for n in range(2)]
        packer.items = [
            Item(str(n), *(rng.randint(5, 45) / 10 for _ in range(3)), 1)
            for n in range(20)
        ]
        packer.pack(bigger_first, distribute_items, min_support=min_support)
        for bin in packer.bins:
            assert find_problems(bin, min_support=min_support) == []
            stacked += sum(item.position[1] > 0 for item in bin.items)
    assert stacked


def test_the_limit_lasts_for_one_call():
    bin = Bin("bin", 4, 2, 1, 9)
    packer = pack(
        [bin], [fixed("small", 1, 1, 1), fixed("long", 4, 1, 1)], min_support=1
    )
    assert names(bin.items) == ["small"]

    # By hand, the caller decides.
    assert bin.put_item(fixed("by hand", 4, 1, 1), [0, 1, 0])
    bin.clear()

    packer.pack(item_order="unchanged")
    assert names(bin.items) == ["small", "long"]


def test_items_placed_by_hand_give_support():
    bin = Bin("bin", 4, 2, 1, 9)
    assert bin.put_item(fixed("by hand", 4, 1.5, 1), [0, 0, 0])
    pack([bin], [fixed("top", 4, 0.5, 1)], min_support=1)

    assert names(bin.items) == ["by hand", "top"]


@pytest.mark.parametrize("value", [-0.1, 1.1, 80, float("nan"), "a lot", None, [1]])
def test_a_wrong_limit_is_rejected_without_changing_anything(value):
    bin = Bin("bin", 4, 2, 1, 9)
    packer = pack([bin], [fixed("small", 1, 1, 1)])

    with pytest.raises((TypeError, ValueError), match="min_support must be a number"):
        packer.pack(min_support=value)

    assert names(bin.items) == ["small"]


def test_heights_with_float_noise_still_touch():
    # Two thirds, as one item and as two: the tops differ in the last digit.
    bin = Bin("bin", 2, 2, 1, 9)
    assert bin.put_item(fixed("whole", 1, 2 / 3, 1), [0, 0, 0])
    assert bin.put_item(fixed("half", 1, 1 / 3, 1), [1, 0, 0])
    assert bin.put_item(fixed("other half", 1, 1 / 3, 1), [1, 1 / 3, 0])
    pack([bin], [fixed("top", 2, 1, 1)], min_support=1)

    assert "top" in names(bin.items)


def test_a_row_of_float_sizes_gives_full_support():
    bin = Bin("bin", 4, 2, 1, 9)
    for n in range(3):
        assert bin.put_item(fixed(str(n), 4 / 3, 1, 1), [n * 4 / 3, 0, 0])
    pack([bin], [fixed("top", 4, 1, 1)], min_support=1)

    assert "top" in names(bin.items)
