"""Confirmed bugs, written as the behavior we want.

Each test is a strict expected failure: when a fix lands, the test starts to pass,
the suite fails, and the marker has to be removed in the same change.
"""

import pytest
from packing_checker import find_problems

from py3dbp import Bin, Item, Packer


def known_bug(reason):
    return pytest.mark.xfail(reason=reason, raises=AssertionError, strict=True)


@known_bug("#25: bins share Item objects, so later bins overwrite earlier positions")
def test_every_bin_keeps_its_own_placements():
    packer = Packer()
    packer.add_bin(Bin("wide", 4, 1, 1, 10))
    packer.add_bin(Bin("tall", 1, 5, 1, 10))
    packer.add_item(Item("a", 2, 1, 1, 1))
    packer.add_item(Item("b", 2, 1, 1, 1))
    packer.pack()

    assert [len(bin.items) for bin in packer.bins] == [2, 2]
    assert [find_problems(bin) for bin in packer.bins] == [[], []]


@known_bug("#33: pack() keeps the results of the previous call")
def test_pack_can_be_called_twice():
    packer = Packer()
    bin = Bin("bin", 4, 4, 4, 10)
    packer.add_bin(bin)
    packer.add_item(Item("a", 2, 2, 2, 1))
    packer.pack()
    packer.pack()

    assert [item.name for item in bin.items + bin.unfitted_items] == ["a"]


@known_bug("#33: a reused Bin keeps the items of the previous Packer")
def test_bin_can_be_reused_in_a_new_packer():
    bin = Bin("bin", 4, 4, 4, 10)
    for name in ("first", "second"):
        packer = Packer()
        packer.add_bin(bin)
        packer.add_item(Item(name, 2, 2, 2, 1))
        packer.pack()

    assert [item.name for item in bin.items] == ["second"]


@known_bug("put_item gives up after the first in-bounds rotation that overlaps")
def test_all_rotations_are_tried():
    bin = Bin("bin", 3, 3, 1, 10)
    assert bin.put_item(Item("obstacle", 1, 1, 1, 1), [2, 0, 0])

    assert bin.put_item(Item("bar", 3, 1, 1, 1), [0, 0, 0])


@known_bug("an item rejected by weight keeps the attempted position")
def test_overweight_item_keeps_its_position():
    bin = Bin("bin", 4, 4, 4, 1)
    item = Item("heavy", 1, 1, 1, 2)
    assert not bin.put_item(item, [2, 0, 0])

    assert item.position == [0, 0, 0]


@known_bug("rounding shrinks items, so one larger than the bin is accepted")
def test_item_larger_than_the_bin_does_not_fit():
    packer = Packer()
    bin = Bin("bin", 1, 1, 1, 10)
    packer.add_bin(bin)
    packer.add_item(Item("a", 1.0004, 1.0004, 1.0004, 1))
    packer.pack()

    assert bin.items == []
