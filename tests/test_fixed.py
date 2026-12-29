"""What is already in a bin: pack() puts the other items around it."""

import random
from collections import Counter
from math import inf

import pytest
from brute_force import fill_a_bit, make_random_case, solve

from py3dbp import Bin, Goal, Item, Placement, Rotation, pack
from py3dbp._search.bounds import get_bounds
from py3dbp._search.budget import Budget
from py3dbp._search.exact import search
from py3dbp._search.problem import make_problem


def cube(name, side, weight=0, **options):
    return Item(name, side, side, side, weight, **options)


def find(result):
    """Return where each new item is."""
    return {
        p.item.name: tuple(map(float, p.position))
        for packed in result.bins
        for p in packed.placements
    }


def test_new_items_go_around_the_fixed_ones():
    fixed = Placement(Item("fixed", 10, 10, 5), (0, 0, 0))
    box = Bin("box", 10, 10, 10, fixed=[fixed])
    items = [Item(name, 10, 10, 5, rotations=Rotation.WHD) for name in "ab"]
    result = pack(items, [box])

    assert find(result) == {"a": (0, 0, 5)}
    assert result.unplaced == (items[1],)
    assert result.is_optimal
    assert result.placed_volume == 500
    assert result.bins[0].volume_usage == 1


def test_a_fixed_item_can_end_between_two_units_of_the_new_ones():
    box = Bin("box", 10, 7, 7, fixed=[Placement(Item("fixed", 3, 7, 7), (0, 0, 0))])
    assert find(pack([cube("a", 7)], [box])) == {"a": (3, 0, 0)}

    box = Bin("box", "7.3", 7, 7, fixed=[Placement(cube("fixed", "0.3"), (0, 0, 0))])
    assert find(pack([cube("a", 7)], [box])) == {"a": (0.3, 0, 0)}


def test_the_weight_of_a_fixed_item_counts_for_the_bin():
    fixed = [Placement(cube("fixed", 1, 8), (0, 0, 0))]
    box = Bin("box", 9, 9, 9, 10, fixed=fixed)
    result = pack([cube("light", 1, 2), cube("heavy", 1, 3)], [box])

    assert [item.name for item in result.unplaced] == ["heavy"]
    assert result.is_optimal


def test_a_fixed_item_supports_the_new_ones():
    box = Bin("box", 5, 10, 5, fixed=[Placement(cube("fixed", 5), (0, 0, 0))])
    assert find(pack([cube("a", 5)], [box], min_support=1)) == {"a": (0, 5, 0)}


def test_nothing_goes_above_a_fixed_item_that_is_not_stackable():
    fixed = Placement(cube("fixed", 5, stackable=False), (0, 0, 0))
    result = pack([cube("a", 5)], [Bin("box", 5, 10, 5, fixed=[fixed])])
    assert result.unplaced


def test_the_limit_of_a_fixed_item_counts_what_it_already_holds():
    weak = Item("weak", 5, 2, 5, max_weight_on_top=5)
    fixed = [
        Placement(weak, (0, 0, 0)),
        Placement(Item("middle", 5, 2, 5, 3), (0, 2, 0)),
    ]
    box = Bin("box", 5, 9, 5, fixed=fixed)
    result = pack([cube("heavy", 5, 3)], [box], min_support=1)
    assert result.unplaced
    assert find(pack([cube("light", 5, 2)], [box], min_support=1)) == {
        "light": (0, 4, 0)
    }


def test_a_fragile_item_does_not_go_under_a_fixed_one():
    fixed = Placement(Item("beam", 5, 1, 5), (0, 9, 0))
    vase = cube("vase", 5, stackable=False)
    assert pack([vase], [Bin("box", 5, 10, 5, fixed=[fixed])]).unplaced == (vase,)
    assert pack([cube("a", 5)], [Bin("box", 5, 10, 5, fixed=[fixed])]).is_complete


def test_fixed_items_can_float_when_the_others_need_support():
    fixed = Placement(cube("lamp", 1), (2, 4, 2))
    result = pack([cube("a", 4)], [Bin("box", 5, 5, 5, fixed=[fixed])], min_support=1)
    assert result.is_complete


def test_a_half_loaded_bin_is_used_only_if_it_gets_something():
    truck = Bin("truck", 9, 9, 9, cost=5, fixed=[Placement(cube("a", 5), (0, 0, 0))])
    items = [cube("b", 2)] * 3
    result = pack(items, [truck, Bin("box", 6, 2, 2)])
    assert [packed.bin.name for packed in result.bins] == ["box"]
    assert result.cost == 1

    free = Bin("truck", 9, 9, 9, cost=0, fixed=truck.fixed)
    result = pack(items, [Bin("box", 6, 2, 2), free])
    assert [packed.bin.name for packed in result.bins] == ["truck"]


def test_equal_bins_with_different_fixed_items_are_different():
    fixed = Placement(cube("fixed", 5), (0, 0, 0))
    bins = [Bin("box", 5, 5, 5, fixed=[fixed]), Bin("box", 5, 5, 5)]
    result = pack([cube("a", 5)], bins)
    assert result.bins[0].bin == bins[1]


def test_a_full_bin_holds_nothing_more():
    fixed = Placement(cube("fixed", 5), (0, 0, 0))
    result = pack([cube("a", 1)], [Bin("box", 5, 5, 5, fixed=[fixed])])
    assert not result.bins
    assert result.is_optimal


def test_the_proof_works_in_the_middle_of_the_bin():
    # The column leaves four corners of 4 x 4, and each one holds one item.
    column = Placement(Item("column", 2, 9, 2, rotations=Rotation.WHD), (4, 0, 4))
    items = [Item("a", 4, 9, 4, rotations=Rotation.WHD)] * 5
    result = pack(items, [Bin("box", 10, 9, 10, fixed=[column])] * 2)
    assert result.is_complete
    assert result.cost == 2
    assert result.is_optimal


def make_case(seed, with_rules, with_shelves):
    rng = random.Random(seed)
    items, bins, goal, support = make_random_case(rng, with_rules)
    bins = [fill_a_bit(rng, bin, with_rules, with_shelves) for bin in bins]
    return items, bins, goal, support


@pytest.mark.parametrize("with_rules", [False, True])
@pytest.mark.parametrize("with_shelves", [False, True])
@pytest.mark.parametrize("start", range(5))
def test_it_agrees_with_brute_force(start, with_shelves, with_rules):
    found = Counter()
    for seed in range(start * 40, start * 40 + 40):
        items, bins, goal, support = make_case(seed, with_rules, with_shelves)
        costs = solve(items, bins, goal, support)
        best = max(costs), costs[max(costs)]

        result = pack(items, bins, goal=goal, min_support=float(support))
        assert result.is_valid
        got = result.placed_volume, result.cost
        assert got[0] <= best[0], seed
        assert result.volume_bound >= best[0], seed
        assert result.cost_bound <= min(c for v, c in costs.items() if v >= got[0])
        if result.is_optimal:
            assert got == best, seed
        found["best"] += got == best
        found["proved"] += result.is_optimal
        found["used"] += any(
            b.shelves or b.blocked if with_shelves else b.fixed for b in bins
        )

        # The exhaustive search alone, until it ends.
        problem = make_problem(items, bins, goal, support)
        if problem.boxes:
            plan, bounds = search(problem, (), get_bounds(problem, 0), Budget(inf))
            volume = problem.volume - problem.score(plan).unplaced_volume
            assert bounds.volume * problem.length_unit**3 >= best[0], seed
            limits = [
                level.max_weight for c in problem.containers for level in c.levels
            ]
            if not problem.has_physics and not any(n is not None for n in limits):
                assert volume * problem.length_unit**3 == best[0], seed
                assert problem.score(plan).cost * problem.cost_unit == best[1], seed
                assert bounds == (volume, problem.score(plan).cost)
    assert found["used"] > 20
    assert found["best"] >= 38
    assert found["proved"] > 25


def test_the_goal_of_one_bin_counts_only_the_new_items():
    full = Bin("full", 4, 4, 4, fixed=[Placement(cube("a", 3), (0, 0, 0))])
    result = pack(
        [cube("b", 1)] * 40, [full, Bin("empty", 3, 3, 5)], goal=Goal.FILL_BIN
    )
    assert result.bins[0].bin.name == "empty"
    assert result.placed_volume == 40


def test_an_item_just_under_a_fixed_one_that_hangs():
    # The exhaustive search finds this place, and the fast one does not accept it.
    rack = Placement(Item("rack", 60, 20, 60), (30, 90, 0))
    van = Bin("van", 120, 180, 60, fixed=[rack])
    box = Item("box", 60, 90, 60, 10, max_weight_on_top=5)
    result = pack([box] * 3, [van], min_support=0.8)
    assert len(result.unplaced) == 1
    assert result.is_valid
