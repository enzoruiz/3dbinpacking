"""Items that cannot hold others, or only up to a weight."""

import pickle
import random
from copy import copy, deepcopy
from decimal import Decimal

import pytest
from packing_checker import find_problems

from py3dbp import Bin, Item, Packer, RotationType


def fixed(name, width, height, depth, weight=1, **options):
    rotations = [RotationType.RT_WHD]
    return Item(name, width, height, depth, weight, rotations, **options)


def pack(bin, items, **options):
    packer = Packer()
    packer.add_bin(bin)
    packer.items = list(items)
    packer.pack(item_order="unchanged", **options)


def names(items):
    return [item.name for item in items]


def test_items_can_be_stacked_without_limit_by_default():
    item = Item("a", 1, 1, 1, 1)
    assert (item.stackable, item.max_weight_on_top) == (True, None)

    bin = Bin("bin", 1, 2, 1, 2000)
    pack(bin, [item, fixed("heavy", 1, 1, 1, 1000)])
    assert names(bin.items) == ["a", "heavy"]


@pytest.mark.parametrize("weight", [0, 1])
def test_nothing_goes_on_top_of_a_non_stackable_item(weight):
    bin = Bin("bin", 2, 2, 1, 9)
    lamp = fixed("lamp", 1, 1, 1, stackable=False)
    pack(bin, [lamp, *(fixed(str(n), 1, 1, 1, weight) for n in range(3))])

    assert names(bin.items) == ["lamp", "0", "1"]
    assert [item.position[0] for item in bin.items] == [0, 1, 1]
    assert names(bin.unfitted_items) == ["2"]


@pytest.mark.parametrize("y", [1, 2])
@pytest.mark.parametrize(
    ("position", "fits"), [((1, 0), True), ((0, 1), True), ((0.5, 0.5), False)]
)
def test_not_even_with_a_gap_or_a_partial_overlap(y, position, fits):
    bin = Bin("bin", 3, 3, 3, 9)
    lamp = fixed("lamp", 1, 1, 1, stackable=False)
    assert bin.put_item(lamp, [0, 0, 0])

    other = fixed("other", 1, 1, 1)
    assert bin.put_item(other, [position[0], y, position[1]]) is fits
    assert names(bin.items) == (["lamp", "other"] if fits else ["lamp"])


@pytest.mark.parametrize("y", [0, 1])
def test_a_non_stackable_item_does_not_go_below_another(y):
    bin = Bin("bin", 1, 3, 1, 9)
    assert bin.put_item(fixed("above", 1, 1, 1), [0, 2, 0])

    assert not bin.put_item(fixed("lamp", 1, 1, 1, stackable=False), [0, y, 0])
    assert bin.put_item(fixed("box", 1, 1, 1), [0, y, 0])


def test_a_non_stackable_item_can_go_on_top():
    bin = Bin("bin", 1, 2, 1, 9)
    pack(bin, [fixed("box", 1, 1, 1), fixed("lamp", 1, 1, 1, stackable=False)])

    assert names(bin.items) == ["box", "lamp"]


def test_another_rotation_is_tried_next_to_a_non_stackable_item():
    bin = Bin("bin", 3, 2, 3, 9)
    assert bin.put_item(fixed("lamp", 1, 1, 1, stackable=False), [0, 0, 0])
    assert bin.put_item(Item("long", 1, 1, 2, 1), [1, 1, 0])
    turned = Item("turned", 1, 1, 2, 1, [RotationType.RT_WHD, RotationType.RT_DHW])
    assert bin.put_item(turned, [0, 1, 1]) is True

    bin.clear()
    assert bin.put_item(fixed("lamp", 1, 1, 1, stackable=False), [0, 0, 1])
    turned = Item("turned", 1, 1, 2, 1, [RotationType.RT_WHD, RotationType.RT_DHW])
    assert bin.put_item(turned, [0, 1, 0])
    assert turned.rotation_type == RotationType.RT_DHW


@pytest.mark.parametrize("limit", [20, 20.0, "20"])
@pytest.mark.parametrize(("weight", "fits"), [(20, True), (20.001, False)])
def test_the_weight_on_top_has_a_limit(limit, weight, fits):
    box = fixed("box", 1, 1, 1, 5, max_weight_on_top=limit)
    bin = Bin("bin", 1, 2, 1, 99)
    pack(bin, [box, fixed("top", 1, 1, 1, weight)])
    assert names(bin.items) == (["box", "top"] if fits else ["box"])

    box = fixed("box", 1, 1, 1, 5, max_weight_on_top=limit)
    bin = Bin("bin", 1, 2, 1, 99)
    assert bin.put_item(box, [0, 0, 0])
    assert bin.put_item(fixed("top", 1, 1, 1, weight), [0, 1, 0]) is fits


def test_the_whole_stack_counts():
    bin = Bin("bin", 1, 9, 1, 99)
    box = fixed("box", 1, 1, 1, 5, max_weight_on_top=2)
    pack(bin, [box, *(fixed(str(n), 1, 1, 1) for n in range(3))])

    assert names(bin.items) == ["box", "0", "1"]


def test_the_weight_is_split_by_contact_area():
    # The top rests 3/4 on the left item and 1/4 on the right one.
    for limits, fits in (((9, 3), True), ((8.99, 3), False), ((9, 2.99), False)):
        bin = Bin("bin", 4, 2, 1, 99)
        left = fixed("left", 3, 1, 1, max_weight_on_top=limits[0])
        right = fixed("right", 1, 1, 1, max_weight_on_top=limits[1])
        assert bin.put_item(left, [0, 0, 0])
        assert bin.put_item(right, [3, 0, 0])
        assert bin.put_item(fixed("top", 4, 1, 1, 12), [0, 1, 0]) is fits


def test_an_item_that_was_already_there_counts_when_a_new_one_goes_below():
    bin = Bin("bin", 1, 3, 1, 99)
    assert bin.put_item(fixed("above", 1, 1, 1, 5), [0, 1, 0])

    assert not bin.put_item(fixed("weak", 1, 1, 1, max_weight_on_top=4), [0, 0, 0])
    assert bin.put_item(fixed("strong", 1, 1, 1, max_weight_on_top=5), [0, 0, 0])


def test_weights_split_in_thirds_add_up_to_the_exact_limit():
    bin = Bin("bin", 3, 3, 1, 99)
    assert bin.put_item(fixed("base", 3, 1, 1, max_weight_on_top=10), [0, 0, 0])
    for x in range(3):
        assert bin.put_item(fixed(str(x), 1, 1, 1, 0), [x, 1, 0])

    assert bin.put_item(fixed("top", 3, 1, 1, 10), [0, 2, 0])


def test_a_full_item_does_not_block_the_rest_of_the_bin():
    # Taking out one support leaves all the weight on the other.
    bin = Bin("bin", 3, 2, 1, 99)
    weak, other = fixed("weak", 1, 1, 1, max_weight_on_top=5), fixed("other", 1, 1, 1)
    assert bin.put_item(weak, [0, 0, 0])
    assert bin.put_item(other, [1, 0, 0])
    assert bin.put_item(fixed("top", 2, 1, 1, 10), [0, 1, 0])
    bin.remove_item(other)

    assert bin.put_item(fixed("beside", 1, 1, 1), [2, 0, 0])


def test_the_limit_is_rounded_down():
    box = fixed("box", 1, 1, 1, max_weight_on_top=1.0019)
    bin = Bin("bin", 1, 2, 1, 99)
    pack(bin, [box, fixed("top", 1, 1, 1, 1.0011)])

    assert names(bin.items) == ["box"]


@pytest.mark.parametrize("distribute_items", [False, True])
@pytest.mark.parametrize("min_support", [0, 0.7])
def test_random_results_respect_the_limits(min_support, distribute_items):
    rng = random.Random(44)
    held = 0
    for _ in range(40):
        packer = Packer()
        packer.bins = [Bin(str(n), 8, 8, 8, 99) for n in range(2)]
        packer.items = [
            Item(
                str(n),
                *(rng.randint(1, 5) for _ in range(3)),
                rng.randint(0, 50) / 10,
                stackable=rng.random() < 0.8,
                max_weight_on_top=rng.choice([None, 0, 1.5, 6]),
            )
            for n in range(20)
        ]
        packer.pack(
            rng.random() < 0.5,
            distribute_items=distribute_items,
            min_support=min_support,
        )
        for bin in packer.bins:
            assert find_problems(bin, min_support) == []
            held += sum(item.position[1] > 0 for item in bin.items)
    assert held


@pytest.mark.parametrize("limit", [-1, float("nan"), float("inf"), "a lot"])
def test_a_wrong_limit_is_rejected(limit):
    with pytest.raises(ValueError, match="max_weight_on_top of 'box'"):
        Item("box", 1, 1, 1, 1, max_weight_on_top=limit)


@pytest.mark.parametrize("height", [1 / 3, 10 / 3, 1234 / 7])
def test_heights_with_float_noise_still_touch(height):
    bin = Bin("bin", 9, 999, 9, 999)
    assert bin.put_item(fixed("a", 1, height, 1), [0, 0, 0])
    assert bin.put_item(fixed("b", 1, height, 1, max_weight_on_top=1), [0, height, 0])

    for y in (2 * height, height + height):
        assert not bin.put_item(fixed("heavy", 1, 1, 1, 100), [0, y, 0])
    assert bin.put_item(fixed("light", 1, 1, 1, 1), [0, 2 * height, 0])


def test_float_noise_does_not_put_neighbors_above_each_other():
    # The lamp ends at 1.333333333333334 and the other starts at 1.33333333333333.
    bin = Bin("bin", 9, 9, 9, 99)
    lamp = fixed("lamp", 2 / 3, 1, 1, stackable=False)
    assert bin.put_item(lamp, [2 / 3, 0, 0])

    assert bin.put_item(fixed("other", 1, 1, 1), [4 / 3, 1, 0])


def test_float_noise_does_not_exceed_the_limit():
    bin = Bin("bin", 9, 9, 9, 99)
    for x in (0, 4 / 3):
        support = fixed("support", 4 / 3, 1, 1, max_weight_on_top=1)
        assert bin.put_item(support, [x, 0, 0])

    # Half of the weight goes to each support.
    assert bin.put_item(fixed("top", 4 / 3, 1, 1, 2), [2 / 3, 1, 0])


def test_a_copy_made_while_packing_can_be_used():
    class BinWithTrials(Bin):
        trials = 0

        def put_item(self, item, pivot):
            if super().put_item(item, pivot):
                return True
            trial = deepcopy(self)
            assert not Bin.put_item(trial, copy(item), pivot)
            self.trials += 1
            return False

    bin = BinWithTrials("bin", 1, 4, 1, 99)
    box = fixed("box", 1, 1, 1, max_weight_on_top=2)
    pack(bin, [box, *(fixed(str(n), 1, 1, 1) for n in range(5))])

    assert names(bin.items) == ["box", "0", "1"]
    assert bin.trials


@pytest.mark.parametrize("change", ["weight", "position"])
def test_items_changed_while_packing_are_checked_again(change):
    class BinThatRetries(Bin):
        def put_item(self, item, pivot):
            if super().put_item(item, pivot):
                return True
            if item.name != "c" or pivot != [0, 2, 0]:
                return False
            if change == "weight":
                self.items[1].weight = 0
            else:
                self.items[1].position = [5, 0, 0]
            return super().put_item(item, [0, 2 if change == "weight" else 1, 0])

    bin = BinThatRetries("bin", 1, 3, 1, 99)
    box = fixed("box", 1, 1, 1, max_weight_on_top=2)
    pack(bin, [box, fixed("b", 1, 1, 1, 2), fixed("c", 1, 1, 1, 2)])

    assert names(bin.items) == ["box", "b", "c"]


def test_a_film_does_not_rest_on_itself():
    bin = Bin("bin", 1, 2000, 1, 99)
    film = "0.000000001"
    assert bin.put_item(fixed("base", 1, 1000, 1, max_weight_on_top=2), [0, 0, 0])
    assert bin.put_item(fixed("film", 1, film, 1), [0, 1000, 0])

    top = fixed("top", 1, 1, 1)
    assert bin.put_item(top, [0, Decimal("1000.000000001"), 0])
    assert not bin.put_item(fixed("extra", 1, 1, 1), [0, Decimal("1001.000000001"), 0])


@pytest.mark.parametrize(
    "make_copy", [deepcopy, lambda b: pickle.loads(pickle.dumps(b))]
)
def test_a_copied_bin_does_not_keep_old_weights(make_copy):
    bin = Bin("bin", 1, 3, 1, 9)
    pack(bin, [fixed("base", 1, 1, 1)])
    assert bin.put_item(fixed("box", 1, 1, 1, max_weight_on_top=1), [0, 1, 0])
    bin = make_copy(bin)

    # They would refer to items that this bin does not have.
    assert bin._stack is None
    assert not bin.put_item(fixed("heavy", 1, 1, 1, 2), [0, 2, 0])
    assert bin.put_item(fixed("light", 1, 1, 1, 1), [0, 2, 0])
