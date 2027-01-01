"""What goes in first when not everything fits."""

import random
from collections import Counter
from dataclasses import replace
from decimal import Decimal

import pytest
from brute_force import (
    add_balance,
    add_doors,
    fill_a_bit,
    make_random_case,
    replace_values,
    solve,
)

from py3dbp import Bin, Door, Goal, Item, Placement, Rotation, choose_bins, pack
from py3dbp._search import solver
from py3dbp._search.bounds import get_bounds
from py3dbp._search.budget import Budget
from py3dbp._search.exact import search
from py3dbp._search.problem import Load, Placed, make_problem


def slab(name, height, priority=None, **options):
    """Return an item that takes the whole floor of a bin of 10 x 10."""
    flat = Rotation.WHD
    return Item(name, 10, height, 10, rotations=flat, priority=priority, **options)


def box(height, name="bin", **options):
    return Bin(name, 10, height, 10, **options)


def names(result):
    return sorted(p.item.name for packed in result.bins for p in packed.placements)


# The model


def test_an_item_has_a_priority():
    assert Item("a", 1, 1, 1).priority is None
    assert Item("a", 1, 1, 1, priority=3).priority == 3
    assert Item("a", 1, 1, 1, priority=3) != Item("a", 1, 1, 1)


@pytest.mark.parametrize(
    ("value", "error", "message"),
    [
        (0, ValueError, "a: priority must be 1 or more, got 0"),
        (-1, ValueError, "a: priority must be 1 or more, got -1"),
        (True, TypeError, "a: priority must be a whole number, got True"),
        (1.5, TypeError, "a: priority must be a whole number, got 1.5"),
        ("1", TypeError, "a: priority must be a whole number, got '1'"),
    ],
)
def test_a_priority_is_a_whole_number_from_1(value, error, message):
    with pytest.raises(error) as raised:
        Item("a", 1, 1, 1, priority=value)
    assert str(raised.value) == message


# The plan


@pytest.mark.parametrize("goal", Goal)
def test_the_important_ones_go_in_first(goal):
    items = [slab("none", 10), slab("two", 10, 2), slab("one", 10, 1)]
    result = pack(items, [box(20)], goal=goal)
    assert names(result) == ["one", "two"]
    assert result.priority_bounds == (1000, 1000, 0)
    assert result.is_optimal


@pytest.mark.parametrize("goal", Goal)
def test_an_important_item_goes_before_more_volume(goal):
    result = pack([slab("large", 10), slab("small", 6, 1)], [box(10)], goal=goal)
    assert names(result) == ["small"]
    assert result.priority_bounds == (600, 0)
    assert result.volume_bound >= 1000  # with any priority
    assert result.is_optimal


def test_what_matters_less_fills_the_room_that_is_left():
    items = [slab("none", 2), *[slab("one", 8, 1)] * 2]
    result = pack(items, [box(10)])
    assert names(result) == ["none", "one"]
    assert result.is_optimal


def test_the_cost_is_for_the_same_volume_of_each_priority():
    bins = [box(6, "small", cost=1), box(10, "large", cost=5)]
    items = [slab("one", 6, 1), slab("two", 10, 2)]
    result = pack(items, bins, goal=Goal.FILL_BIN)
    assert [packed.bin.name for packed in result.bins] == ["small"]
    assert names(result) == ["one"]
    assert result.cost == result.cost_bound == 1
    assert result.is_optimal


def test_a_group_together_goes_with_its_most_important_item():
    items = [
        slab("two", 10, 2),
        slab("one", 10, 1, group="g"),
        slab("none", 10, group="g"),
    ]
    result = pack(items, [box(20)], together=["g"])
    assert names(result) == ["none", "one"]
    assert result.is_optimal


@pytest.mark.parametrize("goal", Goal)
def test_one_priority_is_the_same_as_none(goal):
    rng = random.Random(7)
    sizes = [[rng.randint(15, 50) for _ in range(3)] for _ in range(25)]
    bins = [Bin("bin", 100, 100, 100)]
    answers = []
    for priority in (None, 3):
        items = [Item("a", *size, priority=priority) for size in sizes]
        result = pack(items, bins, goal=goal)
        assert result.priority_bounds == (result.volume_bound,)
        answers.append(
            [(p.item.size, p.position, p.rotation) for p in packed.placements]
            for packed in result.bins
        )
    assert list(answers[0]) == list(answers[1])


def test_the_stops_do_not_change_the_priority():
    items = [slab("last", 10, stop=2), slab("first", 10, 1, stop=1)]
    result = pack(items, [box(10, door=Door.FRONT)])
    assert names(result) == ["first"]
    assert result.is_optimal


def test_a_fixed_item_can_have_a_priority():
    fixed = Placement(slab("fixed", 4, 1), (0, 0, 0))
    result = pack([slab("a", 6), slab("b", 5, 2)], [box(10, fixed=[fixed])])
    assert names(result) == ["b"]
    assert len(result.priority_bounds) == 2


def test_an_important_item_that_fits_nowhere():
    result = pack([slab("a", 11, 1), slab("b", 5)], [box(10)])
    assert names(result) == ["b"]
    assert result.priority_bounds == (0, 500)
    assert result.is_optimal


def test_nothing_fits_anywhere():
    items = [slab("a", 11, 1), slab("b", 12, 2), slab("c", 13)]
    for bins in ([box(10)], []):
        result = pack(items, bins)
        assert len(result.unplaced) == 3
        assert result.priority_bounds == (0, 0, 0)
        assert result.volume_bound == 0
        assert result.is_optimal


def test_sizes_that_are_too_large_for_a_float():
    large, small = Decimal("1e80"), Decimal("1e-25")
    items = [
        Item("one", large, large, large, priority=1),
        Item("none", large, large, large),
        Item("small", small, small, small),
    ]
    result = pack(items * 2, [Bin("bin", large, large, large * 2)])
    assert names(result)[:2] == ["one", "one"]


def test_no_items():
    assert pack([], [box(10)]).priority_bounds == ()


def make_order(rng, longest=50):
    """Return items with 130 % of the volume of a bin of 100, some important."""
    items, volume = [], 0
    while volume < 1_300_000:
        sides = [rng.randint(15, longest) for _ in range(3)]
        priority = 1 if rng.random() < 0.2 else None
        items.append(Item(f"item-{len(items)}", *sides, priority=priority))
        volume += items[-1].volume
    return items


def test_almost_nothing_important_stays_out():
    rng = random.Random(2400)
    for _ in range(5):
        result = pack(make_order(rng), [Bin("bin", 100, 100, 100)], goal=Goal.FILL_BIN)
        assert all(item.priority is None for item in result.unplaced)
        assert result.placed_volume > 800_000


def test_many_priorities_are_fast():
    rng = random.Random(1)
    items = [replace_values(i, priority=n + 1) for n, i in enumerate(make_order(rng))]
    result = pack(items * 4, [Bin("bin", 100, 100, 100)] * 2)
    first_out = min(item.priority for item in result.unplaced)
    assert first_out > 1
    assert len(result.priority_bounds) == len(items)


def test_choose_bins_accepts_priorities():
    orders = [[slab("one", 6, 1), slab("none", 10)], [slab("none", 5)]]
    choice = choose_bins(orders, [box(6, "small"), box(16, "large", cost=2)], 1)
    assert [bin.name for bin in choice.bins] == ["large"]
    assert choice.is_valid


def test_choose_bins_proves_the_same_with_priorities():
    # They have less volume than the small bin, and only trying everything shows that
    # they do not fit in it.
    answers = []
    for priority in (1, None):
        items = [
            Item("a", 4, 1, 4, priority=priority),
            Item("b", 3, 3, 4),
            Item("c", 2, 2, 1),
        ]
        bins = [Bin("small", 4, 3, 5), Bin("large", 4, 5, 5, cost=3)]
        result = pack(items, bins[:1])
        assert result.is_optimal
        assert result.volume_bound < sum(item.volume for item in items)
        choice = choose_bins([items], bins, 1)
        answers.append((choice.bins, choice.cost, choice.is_optimal))
    assert answers[0] == answers[1]
    assert answers[0][2]


# A better plan can have less volume, and so cost less than what was proved before


def start_with_the_large_bin():
    """Return a problem, and a plan with priority 2 in the large bin."""
    bins = [box(6, "small", cost=1), box(10, "large", cost=5)]
    items = [slab("one", 6, 1), slab("two", 10, 2)]
    problem = make_problem(items, bins, Goal.FILL_BIN)
    size = problem.boxes[1].sizes[0]
    return problem, (Load(1, (Placed(1, 0, 0, 0, *size),)),)


def test_a_better_plan_can_cost_less_in_the_exact_search():
    problem, plan = start_with_the_large_bin()
    placed = problem.worth - problem.score(plan).unplaced_worth
    bounds = get_bounds(problem, placed)
    assert bounds.cost == problem.score(plan).cost
    plan, bounds = search(problem, plan, bounds, Budget(100_000))
    assert [load.container for load in plan] == [0]
    assert bounds.cost == problem.score(plan).cost


def test_a_better_plan_can_cost_less_after_improving(monkeypatch):
    problem, plan = start_with_the_large_bin()
    monkeypatch.setattr(solver, "build_plans", lambda *_: plan)
    monkeypatch.setattr(solver, "PROOF_UNITS", 0)
    better, bounds = solver.solve(problem)
    assert [load.container for load in better] == [0]
    assert bounds.cost == problem.score(better).cost


# The check and the plain values


def test_the_check_finds_a_result_over_a_bound():
    items = [slab("one", 10, 1), slab("two", 10, 2)]
    result = pack(items, [box(20)])
    assert result.check() == []
    for bounds, message in (
        ((999, 1000), "it places more volume of priority 1 than its bound of 999"),
        ((1000, 999), "it places more volume of priority 2 than its bound of 999"),
        ((1000,), "it has 1 priority bounds for 2 priorities"),
    ):
        wrong = replace(result, priority_bounds=tuple(map(Decimal, bounds)))
        assert wrong.check() == [message]
        assert not wrong.is_optimal

    result = pack([slab("one", 10, 1), slab("none", 10)], [box(20)])
    wrong = replace(result, priority_bounds=(Decimal(1000), Decimal(1)))
    assert wrong.check() == [
        "it places more volume without priority than its bound of 1"
    ]


def test_the_plain_values_have_the_priority():
    plain = pack([slab("a", 6, 1), slab("b", 10)], [box(10)]).to_dict()
    assert plain["bins"][0]["placements"][0]["item"]["priority"] == 1
    assert plain["unplaced"][0]["priority"] is None
    assert plain["priority_bounds"] == [600.0, 0.0]


# Against brute force


def make_case(seed, with_rules):
    rng = random.Random(seed)
    items, bins, goal, support = make_random_case(rng, with_rules)
    values = rng.choice(((1, None), (1, 2), (1, 2, None), (1, 2, 3, None)))
    names = rng.choice(((None,), ("x", "y", None)))
    items = [
        replace_values(item, priority=rng.choice(values), group=rng.choice(names))
        for item in items
    ]
    if rng.random() < 0.2:
        bins = [fill_a_bit(rng, bin, with_rules, False) for bin in bins]
    if rng.random() < 0.3:
        items, bins = add_doors(rng, items, bins)
    elif with_rules and rng.random() < 0.4:
        bins = add_balance(rng, bins)
    groups = {
        "apart": [rng.choices("xy", k=2) for _ in range(rng.choice((0, 0, 1)))],
        "together": rng.choice(((), ("x",))),
    }
    if ["x", "x"] in groups["apart"]:
        groups["together"] = ()
    return items, bins, goal, support, groups


def check_case(case, label=None):
    """Check one case, and return if it is the best one and if it is proved.

    Brute force only looks at whole positions, so it can lose when there is a balance.
    """
    items, bins, goal, support, groups = case
    result = pack(items, bins, goal=goal, min_support=float(support), **groups)
    assert result.check() == [], label
    is_exact = all(bin.balance is None for bin in bins)
    levels = sorted({item.priority or 99 for item in items})

    def measure(placed):
        return tuple(
            sum(int(i.volume) for i in placed if (i.priority or 99) == level)
            for level in levels
        )

    costs = solve(items, bins, goal, support, **groups, measure=measure)
    best = max(costs), costs[max(costs)]
    placed = [p.item for packed in result.bins for p in packed.placements]
    got = measure(placed), result.cost
    if is_exact:
        assert got[0] <= best[0], label
        assert costs[got[0]] <= result.cost, label
    assert result.volume_bound >= max(map(sum, costs)), label
    assert result.cost_bound <= costs.get(got[0], result.cost), label
    for n, bound in enumerate(result.priority_bounds):
        same = [volumes[n] for volumes in costs if volumes[:n] == got[0][:n]]
        assert bound >= max(same, default=0), label
    is_best = (got[0], -got[1]) >= (best[0], -best[1])
    if result.is_optimal:
        assert is_best, label
    return is_best, result.is_optimal


@pytest.mark.parametrize("with_rules", [False, True])
@pytest.mark.parametrize("start", range(5))
def test_it_agrees_with_brute_force(start, with_rules):
    found = Counter()
    for seed in range(start * 40, start * 40 + 40):
        best, proved = check_case(make_case(seed, with_rules), seed)
        found["best"] += best
        found["proved"] += proved
    assert found["best"] >= 39
    assert found["proved"] >= 28
