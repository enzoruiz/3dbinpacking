"""Boxes with a similar weight, for orders that need several."""

import random
from collections import Counter
from itertools import product
from math import inf
from time import monotonic

import pytest
from brute_force import add_axles, add_balance, add_doors, fill_a_bit, replace_values
from test_balance import make_order

from py3dbp import Bin, Goal, Item, Placement, pack


def cube(name, weight, **options):
    return Item(name, 10, 10, 10, weight, **options)


FOUR = [cube("a", 10), cube("b", 10), cube("c", 1), cube("d", 1)]


def get_weights(result):
    return sorted(int(packed.total_weight) for packed in result.bins)


# The examples of the issue


def test_e1_each_bin_has_a_heavy_one():
    bins = [Bin("b", 10, 10, 20)] * 2
    result = pack(FOUR, bins, even_weight=True)
    assert get_weights(result) == [11, 11]
    assert get_weights(pack(FOUR, bins)) == [2, 20]


def test_e2_what_goes_together_is_not_divided():
    items = [replace_values(item, group="heavy") for item in FOUR[:2]] + FOUR[2:]
    bins = [Bin("b", 10, 10, 20)] * 2
    result = pack(items, bins, together=["heavy"], even_weight=True)
    assert get_weights(result) == [2, 20]


def test_e3_the_limits_of_the_bins():
    bins = [Bin("weak", 10, 10, 20, 11), Bin("strong", 10, 10, 20)]
    assert get_weights(pack(FOUR, bins, even_weight=True)) == [11, 11]


def test_e4_as_even_as_the_room_lets():
    items = [cube(str(n), weight) for n, weight in enumerate((4, 1, 1, 1, 1))]
    result = pack(items, [Bin("b", 10, 10, 30)] * 2, even_weight=True)
    assert get_weights(result) == [3, 5]


# More cases


def test_the_fixed_ones_count():
    fixed = [Placement(cube("fixed", 9), (0, 0, 0))]
    bins = [Bin("a", 10, 10, 30, fixed=fixed), Bin("b", 10, 10, 20)]
    items = [cube("x", 5), cube("y", 5), cube("z", 1), cube("w", 0)]
    assert get_weights(pack(items, bins, even_weight=True)) == [10, 10]


def test_nothing_to_do():
    bins = [Bin("b", 10, 10, 20)] * 2
    assert pack([], bins, even_weight=True).bins == ()
    for goal in Goal:
        one = pack(FOUR[:2], bins, goal=goal, even_weight=True)
        assert one == pack(FOUR[:2], bins, goal=goal)


def test_it_stops_in_time():
    items = make_order(random.Random(1), 300)
    start = monotonic()
    result = pack(items, [Bin("b", 240, 240, 100)] * 20, time_limit=1, even_weight=True)
    assert monotonic() - start < 2.5
    assert result.check() == []


# Random cases


def make_case(seed):
    """Return items that need several bins, and some rules."""
    rng = random.Random(seed)
    items = [
        Item(
            f"item-{n}",
            *(rng.randint(1, 3) for _ in range(3)),
            weight=rng.randint(0, 9),
            stackable=rng.random() < 0.9,
            group=rng.choice(("a", "b", None, None)),
        )
        for n in range(rng.randint(3, 14))
    ]
    bins = [
        Bin(
            f"bin-{n % 3}",
            *(rng.randint(3, 4) for _ in range(3)),
            rng.choice((None, 30)),
        )
        for n in range(rng.randint(2, 5))
    ]
    if rng.random() < 0.4:
        bins = [fill_a_bit(rng, bin, True, rng.random() < 0.5) for bin in bins]
    if rng.random() < 0.4:
        items, bins = add_doors(rng, items, bins)
    if rng.random() < 0.3:
        bins = add_balance(rng, bins)
    if rng.random() < 0.2:
        bins = [
            replace_values(
                bin, axles=tuple(replace_values(a, max_load=99) for a in b.axles)
            )
            for bin, b in zip(bins, add_axles(rng, bins), strict=True)
        ]
    rules = rng.choice(
        ({}, {}, {"together": ["a"]}, {"apart": [("a", "b")]}, {"apart": [("a", "a")]})
    )
    return items, bins, {"min_support": rng.choice((0, 0.8)), **rules}


@pytest.mark.parametrize("start", [0, 200])
def test_only_the_weights_change(start):
    better = 0
    for seed in range(start, start + 200):
        items, bins, rules = make_case(seed)
        before = pack(items, bins, **rules)
        after = pack(items, bins, even_weight=True, **rules)
        assert after.check() == [], seed
        assert Counter(b.bin for b in after.bins) == Counter(b.bin for b in before.bins)
        assert Counter(after.unplaced) == Counter(before.unplaced), seed
        assert after.cost == before.cost, seed
        assert after.is_optimal == before.is_optimal, seed
        old, new = get_weights(before), get_weights(after)
        if old:
            assert old[0] <= new[0] <= new[-1] <= old[-1], seed
            better += old != new
    assert better >= 60


def find_most_even(items, bins):
    """Return the smallest difference of weight with all the bins, trying everything."""
    best = inf
    for choice in product(range(len(bins)), repeat=len(items)):
        parts = [
            [item for item, n in zip(items, choice, strict=True) if n == number]
            for number in range(len(bins))
        ]
        weights = [sum(int(item.weight) for item in part) for part in parts]
        difference = max(weights) - min(weights)
        if difference < best and all(
            part and pack(part, [bin]).is_complete
            for part, bin in zip(parts, bins, strict=True)
        ):
            best = difference
    return best


def compare_with_all(seed):
    """Return how far a small case is from the most even one, or None."""
    rng = random.Random(seed)
    items = [
        Item(str(n), *(rng.randint(1, 3) for _ in range(3)), weight=rng.randint(1, 9))
        for n in range(6)
    ]
    bins = [Bin("b", 3, 3, 3)] * 2
    result = pack(items, bins, even_weight=True)
    if not result.is_complete or result.bins_used < 2:
        return None
    weights = get_weights(result)
    return weights[-1] - weights[0] - find_most_even(items, bins)


def test_small_cases_are_almost_always_the_most_even():
    found = [compare_with_all(seed) for seed in range(60)]
    known = [distance for distance in found if distance is not None]
    assert len(known) >= 15
    assert min(known) >= 0
    assert known.count(0) >= len(known) * 0.8
