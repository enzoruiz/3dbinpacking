"""Checks on the values given by the caller."""

from decimal import Decimal

import pytest
from packing_checker import find_problems

from py3dbp import Bin, Item, Packer

SIZES = ["width", "height", "depth"]
BAD_NUMBERS = ["abc", float("nan"), float("inf")]


def make(cls, field, value):
    values = {"width": 1, "height": 1, "depth": 1}
    values["weight" if cls is Item else "max_weight"] = 1
    return cls("x", **{**values, field: value})


@pytest.mark.parametrize("cls", [Item, Bin])
@pytest.mark.parametrize("field", SIZES)
@pytest.mark.parametrize("value", [0, -1, -0.5, "0", Decimal(-2), *BAD_NUMBERS])
def test_sizes_must_be_positive_numbers(cls, field, value):
    with pytest.raises(ValueError, match=f"{field} of 'x'"):
        make(cls, field, value)


@pytest.mark.parametrize(("cls", "field"), [(Item, "weight"), (Bin, "max_weight")])
@pytest.mark.parametrize("value", [-1, "-0.1", *BAD_NUMBERS])
def test_weights_cannot_be_negative(cls, field, value):
    with pytest.raises(ValueError, match=f"{field} of 'x'"):
        make(cls, field, value)


@pytest.mark.parametrize(("cls", "field"), [(Item, "weight"), (Bin, "max_weight")])
def test_missing_values_are_rejected(cls, field):
    for name in (*SIZES, field):
        with pytest.raises(TypeError, match=f"{name} of 'x'"):
            make(cls, name, None)


@pytest.mark.parametrize("value", [1, 1.5, "1.5", Decimal("1.5"), 0.0001])
def test_valid_values_are_kept_as_given(value):
    item = make(Item, "width", value)
    assert item.width == value and type(item.width) is type(value)


def test_items_and_bins_without_weight_are_valid():
    bin = Bin("bin", 1, 1, 1, 0)
    packer = Packer()
    packer.add_bin(bin)
    packer.add_item(Item("a", 1, 1, 1, 0))
    packer.pack()

    assert [item.name for item in bin.items] == ["a"]


def pack(bin, *items, **options):
    packer = Packer()
    packer.add_bin(bin)
    for item in items:
        packer.add_item(item)
    packer.pack(**options)
    return packer


def test_fractional_items_placed_before_packing():
    bin = Bin("bin", 1.5, 1, 1, 9.5)
    fixed = Item("fixed", 0.5, 1, 1, 0.5)
    assert bin.put_item(fixed, [0.1, 0, 0])

    pack(bin, Item("a", 0.9, 1, 1, 1.5), Item("b", 0.9, 1, 1, 1))

    assert [item.name for item in bin.items] == ["fixed", "a"]
    assert fixed.position == [Decimal("0.1"), 0, 0]
    assert bin.get_total_weight() == 2
    assert find_problems(bin) == []


def test_fractional_items_placed_after_packing():
    bin = Bin("bin", 0.3, 1, 1, 9)
    pack(bin, Item("a", 0.1, 1, 1, 1))

    assert bin.put_item(Item("b", 0.1, 1, 1, 0.5), [0.1, 0, 0])
    assert not bin.put_item(Item("c", 0.1, 1, 1, 0.5), [0.15, 0, 0])
    assert bin.put_item(Item("d", 0.1, 1, 1, 0.5), [0.1 + 0.1, 0, 0])
    assert find_problems(bin) == []


def test_item_placed_by_hand_is_not_rounded():
    bin = Bin("bin", 2, 1, 1, 9)
    fixed = Item("fixed", 1.00001, 1, 1, 1)
    assert bin.put_item(fixed, [0, 0, 0])
    pack(bin, fixed, Item("a", 0.999, 1, 1, 1))

    assert fixed.width == Decimal("1.00001")
    assert [item.name for item in bin.items] == ["fixed", "a"]
    assert find_problems(bin) == []


def test_fractional_weights_with_put_item():
    bin = Bin("bin", 9, 9, 9, 0.3)
    assert bin.put_item(Item("a", 1, 1, 1, 0.1), [0, 0, 0])
    assert bin.put_item(Item("b", 1, 1, 1, 0.2), [1, 0, 0])
    assert not bin.put_item(Item("c", 1, 1, 1, 0.0001), [2, 0, 0])


def test_no_item_is_lost_when_a_distribution_fails_halfway(monkeypatch):
    bins = [Bin(str(n), 1, 1, 1, 9) for n in range(3)]
    packer = Packer()
    packer.bins = list(bins)
    packer.items = [Item(name, 1, 1, 1, 1) for name in "abc"]
    pack_to_bin = packer.pack_to_bin

    def fail_after_packing(bin, item):
        pack_to_bin(bin, item)
        if bin is bins[1]:
            raise RuntimeError

    monkeypatch.setattr(packer, "pack_to_bin", fail_after_packing)
    with pytest.raises(RuntimeError):
        packer.pack(distribute_items=True)
    monkeypatch.undo()
    packer.pack(distribute_items=True)

    assert [[item.name for item in bin.items] for bin in bins] == [["a"], ["b"], ["c"]]
    assert packer.items == []


def test_item_rejected_by_a_packed_bin_is_not_changed():
    packed = Bin("packed", 0.5, 0.5, 0.5, 9)
    pack(packed)
    item = Item("a", 1.5, 1, 1, 1.5)

    assert not packed.put_item(item, [0, 0, 0])
    assert [type(v) for v in (item.width, item.weight)] == [float, float]
    assert Bin("new", 2.5, 2.5, 2.5, 9).put_item(item, [0.5, 0, 0])


def test_float_noise_does_not_reject_items_before_packing():
    bin = Bin("bin", 0.3, 1, 1, 9)
    for n, x in enumerate((0, 0.1, 0.1 + 0.1)):
        item = Item(str(n), 0.1, 1, 1, 1)
        assert bin.put_item(item, [x, 0, 0])
        # Without pack(), numbers stay as the caller gave them.
        assert type(item.width) is float and item.position == [x, 0, 0]
    assert not bin.put_item(Item("extra", 0.1, 1, 1, 1), [0.2, 0, 0])
    assert [item.name for item in bin.items] == ["0", "1", "2"]


def test_packed_item_can_move_to_a_bin_that_was_not_packed():
    item = Item("a", 0.5, 1, 1, 1)
    pack(Bin("old", 1, 1, 1, 9), item)

    assert Bin("new", 1.0, 1, 1, 9).put_item(item, [0.5, 0, 0])


def test_weight_limit_uses_an_overridden_total_weight():
    class BinWithTare(Bin):
        def get_total_weight(self):
            return super().get_total_weight() + 5

    bin = BinWithTare("bin", 9, 9, 9, 7)
    assert bin.put_item(Item("a", 1, 1, 1, 2), [0, 0, 0])
    assert not bin.put_item(Item("b", 1, 1, 1, 1), [1, 0, 0])
    pack(bin, Item("c", 1, 1, 1, 1))
    assert [item.name for item in bin.items] == ["a"]


@pytest.mark.parametrize(
    ("first", "second", "fits"), [(0.5004, 0.4999, False), (0.5006, 0.4994, True)]
)
def test_weight_limit_is_exact_before_packing(first, second, fits):
    bin = Bin("bin", 9, 9, 9, 1)
    assert bin.put_item(Item("a", 1, 1, 1, first), [0, 0, 0])

    assert bin.put_item(Item("b", 1, 1, 1, second), [1, 0, 0]) is fits


@pytest.mark.parametrize(
    ("by_hand", "packed", "fits"), [(5.4, 5, False), (5.6, 4, True), (5, 5, True)]
)
def test_weight_limit_is_exact_next_to_an_item_placed_by_hand(by_hand, packed, fits):
    bin = Bin("bin", 9, 9, 9, 10)
    assert bin.put_item(Item("by hand", 1, 1, 1, by_hand), [0, 0, 0])
    pack(bin, Item("packed", 1, 1, 1, packed), number_of_decimals=0)

    assert len(bin.items) == (2 if fits else 1)
    assert len(bin.unfitted_items) == (0 if fits else 1)


def test_very_large_weights_can_be_packed():
    bin = Bin("bin", 9, 9, 9, 10**20)
    pack(bin, Item("a", 1, 1, 1, 10**20))

    assert len(bin.items) == 1
