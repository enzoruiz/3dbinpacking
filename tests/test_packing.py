"""Behavior of the public packing API."""

import random
from copy import deepcopy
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


def test_every_bin_keeps_its_own_placements():
    """#25: bins shared Item objects, so later bins overwrote earlier positions."""
    items = [Item("a", 2, 1, 1, 1), Item("b", 2, 1, 1, 1)]
    packer = pack([Bin("wide", 4, 1, 1, 10), Bin("tall", 1, 5, 1, 10)], items)

    assert [names(bin.items) for bin in packer.bins] == [["a", "b"], ["a", "b"]]
    assert [find_problems(bin) for bin in packer.bins] == [[], []]
    # The caller's own items describe the last bin, as in 1.1.2.
    assert packer.bins[-1].items == items


def test_every_bin_is_valid_when_all_try_the_same_items():
    rng = random.Random(3)
    for _ in range(50):
        sizes = [[rng.randint(5, 12) for _ in range(3)] for _ in range(3)]
        items = [[rng.randint(1, 6) for _ in range(3)] for _ in range(12)]

        def make(items=items):
            return [Item(str(n), *size, 1) for n, size in enumerate(items)]

        bins = [Bin(str(n), *size, 60) for n, size in enumerate(sizes)]
        pack(bins, make())
        alone = [Bin(str(n), *size, 60) for n, size in enumerate(sizes)]
        for bin in alone:
            pack([bin], make())

        assert [find_problems(bin) for bin in bins] == [[], [], []]
        assert [[item.string() for item in bin.items] for bin in bins] == [
            [item.string() for item in bin.items] for bin in alone
        ]


def snapshot(packer):
    return [
        [item.string() for item in items]
        for bin in packer.bins
        for items in (bin.items, bin.unfitted_items)
    ] + [names(packer.items)]


@pytest.mark.parametrize("distribute_items", [False, True])
def test_pack_can_be_repeated(distribute_items):
    """#33: pack() kept the results of the previous call."""
    bins = [Bin("small", 3, 3, 3, 10), Bin("big", 4, 4, 4, 10)]
    items = [Item(str(n), 2, 2, 1 + n % 3, 1) for n in range(12)]
    packer = pack(bins, items, distribute_items=distribute_items)
    first = snapshot(packer)
    assert bins[0].items and bins[1].items and bins[1].unfitted_items

    packer.pack(distribute_items=distribute_items)

    assert snapshot(packer) == first


def test_bin_can_be_reused_in_a_new_packer():
    """#33: a reused Bin kept the items of the previous Packer."""
    bin = Bin("bin", 4, 4, 4, 10)
    for distribute_items in (False, True):
        for name in ("first", "second"):
            pack([bin], [Item(name, 2, 2, 2, 1)], distribute_items=distribute_items)
            assert names(bin.items) == [name]


def test_repeating_a_distribution_after_another_packer_used_the_bin():
    bin = Bin("bin", 4, 4, 4, 10)
    packer = pack([bin], [Item("mine", 2, 2, 2, 1)], distribute_items=True)
    pack([bin], [Item("other", 2, 2, 2, 1)], distribute_items=True)

    packer.pack(distribute_items=True)

    assert names(bin.items) == ["mine"]


def test_leftovers_can_be_distributed_to_new_bins():
    first = Bin("first", 2, 2, 2, 10)
    packer = pack(
        [first], [Item(n, 2, 2, 2, 1) for n in ("a", "b")], distribute_items=True
    )
    packer.bins = [Bin("second", 2, 2, 2, 10)]

    packer.pack(distribute_items=True)

    assert names(first.items) == ["a"]
    assert names(packer.bins[0].items) == ["b"]
    assert packer.items == []


def test_items_placed_by_hand_are_kept():
    bin = Bin("bin", 4, 4, 4, 10)
    assert bin.put_item(Item("fixed", 4, 4, 2, 1), [0, 0, 0])

    packer = pack([bin], [Item("a", 4, 4, 2, 1)])
    packer.pack()

    assert names(bin.items) == ["fixed", "a"]
    assert find_problems(bin) == []


def test_all_rotations_are_tried():
    bin = Bin("bin", 3, 3, 1, 10)
    assert bin.put_item(Item("obstacle", 1, 1, 1, 1), [2, 0, 0])

    bar = Item("bar", 3, 1, 1, 1)
    assert bin.put_item(bar, [0, 0, 0])
    assert bar.get_dimension() == [1, 3, 1]
    assert find_problems(bin) == []


@pytest.mark.parametrize(
    ("item", "pivot"),
    [(Item("heavy", 1, 1, 1, 2), [2, 0, 0]), (Item("large", 5, 1, 1, 1), [0, 0, 0])],
)
def test_rejected_item_is_not_changed(item, pivot):
    bin = Bin("bin", 4, 4, 4, 1)
    item.position = [1, 1, 1]
    item.rotation_type = 2

    assert not bin.put_item(item, pivot)

    assert (item.position, item.rotation_type) == ([1, 1, 1], 2)
    assert bin.items == []


def test_item_larger_than_the_bin_does_not_fit():
    bin = Bin("bin", 1, 1, 1, 10)
    pack([bin], [Item("a", 1.0004, 1.0004, 1.0004, 1)])

    assert bin.items == []


@pytest.mark.parametrize("value", [1.1, "1.1", Decimal("1.1"), 3.3 / 3, 1.1000000001])
def test_only_float_noise_is_ignored_when_rounding(value):
    bin = Bin("bin", value, 1, 1, value)
    item = Item("a", value, 1, 1, value)
    pack([bin], [item], number_of_decimals=1)

    exact = value != 1.1000000001
    assert item.width == item.weight == Decimal("1.1" if exact else "1.2")
    assert bin.width == bin.max_weight == Decimal("1.1")


def test_items_do_not_share_their_initial_position():
    item = Item("a", 1, 1, 1, 1)
    item.position[0] = 9

    assert Item("b", 1, 1, 1, 1).position == [0, 0, 0]


@pytest.mark.parametrize("distribute_items", [False, True])
def test_same_item_added_twice_is_placed_once(distribute_items):
    bins = [Bin("small", 4, 4, 4, 10), Bin("big", 5, 5, 5, 10)]
    items = [Item("a", 2, 2, 2, 1)] * 2
    packer = pack(bins, items, distribute_items=distribute_items)

    # A distribution puts it in one bin; otherwise every bin tries it.
    in_second_bin = [] if distribute_items else ["a"]
    assert [names(bin.items) for bin in bins] == [["a"], in_second_bin]
    if distribute_items:
        assert packer.items == [items[0]]
    assert [find_problems(bin) for bin in bins] == [[], []]


@pytest.mark.parametrize("distribute_items", [False, True])
@pytest.mark.parametrize("position_in_packer", [0, 1])
def test_hand_placed_item_also_in_the_packer_stays(
    distribute_items, position_in_packer
):
    bins = [Bin("small", 4, 4, 4, 10), Bin("big", 5, 5, 5, 10)]
    item = Item("fixed", 1, 1, 1, 1)
    assert bins[position_in_packer].put_item(item, [2, 2, 2])

    pack(bins, [item, Item("b", 1, 1, 1, 1)], distribute_items=distribute_items)

    assert item.position == [2, 2, 2]
    assert names(bins[position_in_packer].items).count("fixed") == 1
    assert [find_problems(bin) for bin in bins] == [[], []]


def test_distributing_over_other_bins_loses_no_item():
    first, second = Bin("first", 2, 2, 2, 10), Bin("second", 2, 2, 2, 10)
    items = [Item(name, 2, 2, 2, 1) for name in "ab"]
    packer = pack([first], items, distribute_items=True)
    for bins in ([second], [first, second]):
        packer.bins = bins
        packer.pack(distribute_items=True)

    assert sorted(names(first.items + second.items)) == ["a", "b"]
    assert packer.items == []


def test_copied_packer_can_be_packed_again():
    packer = pack([Bin("bin", 2, 2, 2, 9)], [Item("a", 2, 2, 2, 1)])
    packer.pack(distribute_items=True)
    copied = deepcopy(packer)
    copied.pack(distribute_items=True)

    assert snapshot(copied) == snapshot(packer)


def test_one_bin_can_be_emptied_by_hand_until_nothing_is_left():
    bin = Bin("bin", 2, 2, 2, 10)
    items = [Item(name, 2, 2, 2, 1) for name in "abc"]
    packer = pack([bin], items, distribute_items=True)
    shipped = names(bin.items)
    for _ in range(2):
        bin.items = []
        packer.pack(distribute_items=True)
        shipped += names(bin.items)

    assert shipped == ["a", "b", "c"]
    assert packer.items == []


def test_unfitted_items_look_the_same_when_repeating():
    bins = [Bin("small", 2, 2, 2, 10), Bin("big", 3, 1, 9, 10)]
    packer = pack(bins, [Item("a", 1, 9, 3, 1)])
    first = snapshot(packer)
    packer.pack()

    assert snapshot(packer) == first


def test_queueing_the_same_items_again_places_them_once():
    items = [Item(name, 2, 2, 2, 1) for name in "ab"]
    bins = [Bin("small", 2, 2, 2, 9), Bin("big", 4, 4, 4, 9)]
    packer = pack(bins, items, distribute_items=True)
    packer.items = list(items)
    packer.pack(distribute_items=True)

    assert [names(bin.items) for bin in packer.bins] == [["a"], ["b"]]
    assert packer.items == []


def test_distribution_updates_the_list_of_the_caller():
    packer = Packer()
    packer.add_bin(Bin("bin", 2, 2, 2, 9))
    packer.items = queue = [Item(name, 2, 2, 2, 1) for name in "ab"]
    packer.pack(distribute_items=True)

    assert names(queue) == ["b"]


def test_bins_do_not_reference_the_packer():
    bin = Bin("bin", 2, 2, 2, 9)
    pack([bin], [Item("a", 1, 1, 1, 1)], distribute_items=True)

    assert not any(isinstance(value, Packer) for value in vars(bin).values())


def test_put_item_accepts_touching_float_sizes():
    bin = Bin("bin", 1, 1, 1, 9)

    assert bin.put_item(Item("a", 0.2, 1, 1, 1), [0.1, 0, 0])
    assert bin.put_item(Item("b", 0.2, 1, 1, 1), [0.3, 0, 0])


def test_no_item_is_lost_or_duplicated_when_bins_change():
    """Two packers share bins; each item is in one bin or queued in its packer."""
    rng = random.Random(4)
    for _ in range(60):
        bins = [Bin(str(n), *(rng.randint(3, 6) for _ in range(3)), 99) for n in "abc"]
        packers = [Packer(), Packer()]
        owned = []
        for packer in packers:
            items = [
                Item(str(n), *(rng.randint(1, 4) for _ in range(3)), 1)
                for n in range(8)
            ]
            packer.items = list(items)
            owned.append({id(item) for item in items})

        for _ in range(6):
            packer = rng.choice(packers)
            packer.bins = rng.choices(bins, k=rng.randint(1, 3))
            packer.pack(distribute_items=True, bigger_first=rng.random() < 0.5)

            assert [find_problems(bin) for bin in bins] == [[], [], []]
            in_bins = [id(item) for bin in bins for item in bin.items]
            assert len(in_bins) == len(set(in_bins))
            queued = [id(item) for item in packer.items]
            assert not set(queued) & set(in_bins)

        # With every bin back, each packer still has all its items.
        for packer, ids in zip(packers, owned, strict=True):
            packer.bins = list(bins)
            packer.pack(distribute_items=True)
            in_bins = [id(item) for bin in bins for item in bin.items]
            assert sorted(in_bins + [id(i) for i in packer.items]) == sorted(ids)


def test_packers_sharing_a_bin_emptied_by_hand_ship_each_item_once():
    bin = Bin("truck", 2, 2, 2, 9)
    packers = [Packer(), Packer()]
    for packer, item_names in zip(packers, ("abc", "xyz"), strict=True):
        packer.add_bin(bin)
        for name in item_names:
            packer.add_item(Item(name, 2, 2, 2, 1))

    shipped = []
    for _ in range(3):
        for packer in packers:
            packer.pack(distribute_items=True)
            shipped += names(bin.items)
            bin.items = []

    assert shipped == ["a", "x", "b", "y", "c", "z"]


@pytest.mark.parametrize("distribute_items", [False, True])
def test_bin_added_twice_is_packed_once(distribute_items):
    small, big = Bin("small", 4, 4, 4, 9), Bin("big", 5, 5, 5, 9)
    packer = pack([small, small, big], [Item("a", 1, 1, 1, 1)], distribute_items=False)
    packer.pack(distribute_items=distribute_items)

    assert names(small.items) == ["a"]
    assert names(big.items) == ([] if distribute_items else ["a"])
