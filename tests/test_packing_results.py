"""Reading and editing the result of a packing."""

import json
from decimal import Decimal

import pytest

from py3dbp import Bin, Item, Packer


def pack(bins, items, **options):
    packer = Packer()
    packer.bins = list(bins)
    packer.items = list(items)
    packer.pack(**options)
    return packer


def names(things):
    return [thing.name for thing in things]


def test_volume_metrics():
    bin = Bin("bin", 4, 5, 10, 9)
    assert (bin.get_used_volume(), bin.get_volume_usage()) == (0, 0.0)

    pack([bin], [Item("a", 2, 5, 5, 1), Item("b", 1, 2, 5, 1), Item("c", 9, 9, 9, 1)])

    assert names(bin.items) == ["b", "a"]
    assert bin.get_used_volume() == Decimal(60)
    assert bin.get_volume_usage() == 0.3


def test_volume_metrics_of_very_small_items():
    bin = Bin("bin", "0.02", "0.02", "0.02", 99)
    pack([bin], [Item(str(n), "0.01", "0.01", "0.01", 1) for n in range(8)])

    assert len(bin.items) == 8
    assert bin.get_volume_usage() == 1.0


@pytest.mark.parametrize("distribute_items", [False, True])
def test_unfit_items_did_not_fit_in_any_bin(distribute_items):
    bins = [Bin("small", 2, 2, 2, 9), Bin("big", 4, 4, 4, 9)]
    items = [Item("a", 1, 1, 1, 1), Item("b", 3, 3, 3, 1), Item("huge", 5, 1, 1, 1)]
    packer = pack(bins, items, distribute_items=distribute_items)

    assert packer.unfit_items == [items[2]]

    packer.bins.append(Bin("huge", 9, 9, 9, 9))
    packer.pack(distribute_items=distribute_items)
    assert packer.unfit_items == []


def test_item_that_only_fits_in_one_bin_is_not_unfit():
    bins = [Bin("flat", 4, 4, 1, 9), Bin("long", 9, 1, 1, 9)]
    items = [Item("square", 3, 3, 1, 1), Item("stick", 8, 1, 1, 1)]
    packer = pack(bins, items)

    assert [names(bin.unfitted_items) for bin in bins] == [["stick"], ["square"]]
    assert packer.unfit_items == []


@pytest.mark.parametrize("distribute_items", [False, True])
def test_unfit_items_without_bins_or_with_repeated_items(distribute_items):
    item = Item("a", 1, 1, 1, 1)
    options = {"distribute_items": distribute_items}

    assert pack([], [item], **options).unfit_items == [item]
    # One object is one physical item, so the second unit is missing.
    assert pack([Bin("b", 9, 9, 9, 9)], [item] * 2, **options).unfit_items == [item]


@pytest.mark.parametrize("distribute_items", [False, True])
def test_item_placed_by_hand_is_not_unfit(distribute_items):
    bin, item = Bin("bin", 2, 2, 2, 9), Item("a", 2, 2, 2, 1)
    assert bin.put_item(item, [0, 0, 0])

    assert pack([bin], [item], distribute_items=distribute_items).unfit_items == []


def test_remove_item_frees_its_place():
    bin = Bin("bin", 2, 1, 1, 9)
    a, b = Item("a", 1, 1, 1, 1), Item("b", 1, 1, 1, 1)
    pack([bin], [a, b])

    bin.remove_item(a)

    assert bin.items == [b]
    assert bin.get_total_weight() == 1
    assert bin.put_item(Item("c", 1, 1, 1, 1), [0, 0, 0])


def test_remove_item_needs_an_item_of_the_bin():
    bin = Bin("bin", 2, 1, 1, 9)
    pack([bin], [Item("a", 1, 1, 1, 1)])

    with pytest.raises(ValueError, match="not in bin"):
        bin.remove_item(Item("a", 1, 1, 1, 1))
    assert names(bin.items) == ["a"]


def test_clear_empties_the_bin():
    bin = Bin("bin", 2, 1, 1, 9)
    assert bin.put_item(Item("fixed", 1, 1, 1, 1), [0, 0, 0])
    packer = pack([bin], [Item("a", 1, 1, 1, 1), Item("b", 1, 1, 1, 1)])
    assert (names(bin.items), names(bin.unfitted_items)) == (["fixed", "a"], ["b"])

    bin.clear()
    assert (bin.items, bin.unfitted_items) == ([], [])

    packer.pack()
    assert names(bin.items) == ["a", "b"]


@pytest.mark.parametrize("empty", [Bin.clear, lambda b: b.remove_item(b.items[0])])
def test_items_taken_out_are_not_distributed_again(empty):
    bin = Bin("bin", 1, 1, 1, 9)
    packer = pack([bin], [Item(n, 1, 1, 1, 1) for n in "ab"], distribute_items=True)
    empty(bin)
    packer.pack(distribute_items=True)

    assert names(bin.items) == ["b"]
    assert packer.items == []


def test_to_dict_describes_the_result():
    bins = [Bin("bin", 3, 2, 1, 9.5)]
    items = [Item("a", 1, 2, 3, 1.5), Item("huge", 9, 9, 9, 1)]
    result = pack(bins, items).to_dict()

    huge = {"name": "huge", "width": 9.0, "height": 9.0, "depth": 9.0, "weight": 1.0}
    assert result == {
        "bins": [
            {
                "name": "bin",
                "width": 3.0,
                "height": 2.0,
                "depth": 1.0,
                "max_weight": 9.5,
                "total_weight": 1.5,
                "volume_usage": 1.0,
                "items": [
                    {
                        "name": "a",
                        "width": 1.0,
                        "height": 2.0,
                        "depth": 3.0,
                        "weight": 1.5,
                        "position": [0.0, 0.0, 0.0],
                        "rotation_type": 3,
                        "dimensions": [3.0, 2.0, 1.0],
                    }
                ],
                "unfitted_items": [huge],
            }
        ],
        "unfit_items": [huge],
    }
    assert json.loads(json.dumps(result)) == result


def test_to_dict_works_before_packing():
    packer = Packer()
    packer.add_bin(Bin("bin", "1.5", 2, 1.0, 9))

    assert packer.to_dict()["bins"][0]["width"] == 1.5
