"""Weight limits stay right when items change between calls."""

from decimal import Decimal

import pytest

from py3dbp import Bin, Item, Packer


def fixed(name, weight=1, limit=None, width=1):
    return Item(name, width, 1, 1, weight, [0], max_weight_on_top=limit)


def packed_bin(width=1):
    bin = Bin("bin", width, 9, 1, 99)
    packer = Packer()
    packer.add_bin(bin)
    packer.pack()
    return bin


@pytest.mark.parametrize(
    ("change", "fits"),
    [
        (lambda bin: setattr(bin.items[1], "weight", 3), False),
        (lambda bin: setattr(bin.items[1], "weight", 0), True),
        (lambda bin: bin.items[1].position.__setitem__(0, 1), True),
        (lambda bin: bin.remove_item(bin.items[1]), True),
    ],
)
def test_changes_between_put_items_count(change, fits):
    bin = packed_bin(width=2)
    assert bin.put_item(fixed("base", limit=3), [0, 0, 0])
    assert bin.put_item(fixed("b", 2), [0, 1, 0])
    assert not bin.put_item(fixed("heavy", 2), [0, 2, 0])
    change(bin)
    top = 1 if len(bin.items) == 1 else 2

    assert bin.put_item(fixed("c", Decimal("1.5")), [0, top, 0]) is fits


def test_an_item_inserted_under_a_stack_passes_its_weight():
    bin = packed_bin(width=2)
    assert bin.put_item(fixed("floor", limit=3, width=2), [0, 0, 0])
    assert bin.put_item(fixed("high", 2, width=2), [0, 2, 0])
    assert bin.put_item(fixed("higher", 1, width=2), [0, 3, 0])

    assert not bin.put_item(fixed("too much", 1), [0, 1, 0])
    assert not bin.put_item(fixed("weak", 0, limit=2), [0, 1, 0])
    assert bin.put_item(fixed("fine", 0, limit=3), [0, 1, 0])


@pytest.mark.parametrize(("extra", "fits"), [("4.5", True), ("4.6", False)])
def test_an_overridden_total_weight_counts_without_rounding(extra, fits):
    class BinWithTare(Bin):
        def get_total_weight(self):
            return super().get_total_weight() + Decimal(extra)

    bin = BinWithTare("bin", 9, 9, 9, 10)
    assert bin.put_item(fixed("by hand", 0.5), [0, 0, 0])
    packer = Packer()
    packer.add_bin(bin)
    packer.add_item(fixed("packed", 5))
    packer.pack(number_of_decimals=0)

    assert (len(bin.items) == 2) is fits
    total = round(Decimal(5.5 if fits else 0.5)) + Decimal(extra)
    assert bin.get_total_weight() == total
