"""Choosing which sizes of bin to have, for some orders."""

import json
import random
import re
from collections import Counter
from dataclasses import FrozenInstanceError, replace
from decimal import Decimal
from fractions import Fraction
from functools import cache
from itertools import combinations

import pytest
from brute_force import solve

from py3dbp import (
    UPRIGHT_ROTATIONS,
    Bin,
    BinChoice,
    Door,
    Item,
    PackingError,
    Placement,
    Rotation,
    Shelf,
    Space,
    choose_bins,
    pack,
)
from py3dbp._search.bounds import Bounds
from py3dbp._search.problem import Load, Placed
from py3dbp._search.solver import solve as solve_problem

MUG = Item("Mug", 10, 10, 10)
ORDERS = [[MUG]] * 4 + [[MUG] * 2] + [[MUG] * 4] * 2
SMALL = Bin("Small", 10, 10, 10, cost=2)
MEDIUM = Bin("Medium", 20, 10, 10, cost=3)
LARGE = Bin("Large", 40, 10, 10, cost=4)
BINS = [SMALL, MEDIUM, LARGE]


def names(choice):
    return [bin.name for bin in choice.bins]


# The choice


@pytest.mark.parametrize(
    ("orders", "sizes", "chosen", "cost", "incomplete"),
    [
        pytest.param(ORDERS, 1, ["Medium"], 27, (), id="E1"),
        pytest.param(ORDERS, 2, ["Small", "Large"], 20, (), id="E2"),
        pytest.param(ORDERS, 3, ["Small", "Medium", "Large"], 19, (), id="E3"),
        pytest.param(ORDERS, 5, ["Small", "Medium", "Large"], 19, (), id="E4"),
        pytest.param([[MUG]] * 4, 3, ["Small"], 8, (), id="E5"),
        pytest.param([*ORDERS, [Item("Rod", 30, 5, 5)]], 1, ["Large"], 32, (), id="E6"),
        pytest.param(
            [*ORDERS, [Item("Rod", 50, 5, 5)]], 2, ["Small", "Large"], 20, (7,), id="E7"
        ),
        pytest.param([], 2, [], 0, (), id="E8"),
    ],
)
def test_the_examples(orders, sizes, chosen, cost, incomplete):
    choice = choose_bins(orders, BINS, sizes)
    assert names(choice) == chosen
    assert choice.cost == cost
    assert choice.incomplete == incomplete
    assert choice.is_optimal
    assert choice.check() == []


def test_without_candidates_no_order_is_complete():  # E9
    choice = choose_bins(ORDERS, [], 2)
    assert (choice.bins, choice.cost, choice.uses) == ((), 0, {})
    assert choice.incomplete == tuple(range(7))
    assert choice.is_optimal


def test_the_result_has_an_answer_for_each_order():
    choice = choose_bins(ORDERS, BINS, 2)
    assert isinstance(choice, BinChoice)
    assert choice.uses == {SMALL: 6, LARGE: 2}
    assert [result.cost for result in choice.results] == [2, 2, 2, 2, 4, 4, 4]
    assert [result.items for result in choice.results] == list(map(tuple, ORDERS))
    assert choice.is_valid
    with pytest.raises(FrozenInstanceError):
        choice.bins = ()


def test_the_chosen_bins_are_in_the_order_of_the_candidates():
    assert names(choose_bins(ORDERS, BINS[::-1], 2)) == ["Large", "Small"]


def test_an_order_can_need_several_boxes():
    choice = choose_bins([[MUG] * 3], [MEDIUM], 1)
    assert (choice.uses, choice.cost) == ({MEDIUM: 2}, 6)

    choice = choose_bins([[MUG] * 3], [SMALL, MEDIUM], 2)
    assert (choice.uses, choice.cost) == ({SMALL: 1, MEDIUM: 1}, 5)
    assert choice.is_optimal


def test_each_time_that_an_order_was_sent_counts():
    four = [MUG] * 4
    assert names(choose_bins([[MUG], four], BINS, 1)) == ["Large"]
    choice = choose_bins([[MUG]] * 9 + [four], BINS, 1)
    assert (names(choice), choice.cost) == (["Small"], 26)


def test_an_order_without_items_is_complete():
    choice = choose_bins([[], [MUG], []], BINS, 1)
    assert (names(choice), choice.cost) == (["Small"], 2)
    assert choice.incomplete == ()
    assert [result.cost for result in choice.results] == [0, 2, 0]
    assert choice.is_optimal

    choice = choose_bins([[], []], BINS, 1)
    assert (choice.bins, choice.cost, choice.incomplete) == ((), 0, ())
    assert choice.is_optimal


def test_equal_candidates_are_one():
    choice = choose_bins(ORDERS, BINS * 2, 5)
    assert choice.candidates == tuple(BINS)
    assert choice.bins == tuple(BINS)


def test_the_same_measures_with_another_limit_or_price_are_another_size():
    brick = Item("Brick", 10, 10, 10, 9)
    weak = Bin("Box", 10, 10, 10, 5, cost=1)
    strong = Bin("Box", 10, 10, 10, 9, cost=2)
    choice = choose_bins([[MUG], [brick]], [weak, strong], 2)
    assert choice.uses == {weak: 1, strong: 1}


def test_more_complete_orders_are_better_than_a_lower_cost():
    big = Bin("Big", 50, 10, 10, cost=100)
    orders = [*[[MUG]] * 9, [Item("Rod", 50, 5, 5)]]
    choice = choose_bins(orders, [SMALL, big], 1)
    assert (names(choice), choice.cost, choice.incomplete) == (["Big"], 1000, ())
    assert choice.is_optimal


def test_the_cost_is_only_of_the_complete_orders():
    order = [MUG, Item("Rod", 50, 5, 5)]  # the mug has a place, and the rod has not
    choice = choose_bins([[MUG], order], BINS, 1)
    assert choice.incomplete == (1,)
    assert choice.results[1].cost == 2
    assert (choice.cost, choice.uses) == (2, {SMALL: 1})
    # A size that only an incomplete order could use is not in the choice.
    assert choose_bins([order], BINS, 1).bins == ()


def test_with_the_same_cost_it_takes_fewer_sizes():
    pair = Bin("Pair", 20, 10, 10, cost=4)  # no better than two of the small ones
    choice = choose_bins([[MUG], [MUG] * 2], [SMALL, pair], 2)
    assert (names(choice), choice.cost) == (["Small"], 6)

    free = [Bin("A", 10, 10, 10, cost=0), Bin("B", 20, 10, 10, cost=0)]
    plank = Item("Plank", 20, 10, 10)
    choice = choose_bins([[MUG], [plank]], free, 2)
    assert (names(choice), choice.cost, choice.is_optimal) == (["B"], 0, True)


@pytest.mark.parametrize("unit", ["0.1", "0.07", "1e-9", "12345678901234567890.5"])
def test_the_costs_are_exact(unit):
    unit = Decimal(unit)
    bins = [Bin(b.name, *b.size, cost=b.cost * unit) for b in BINS]
    choice = choose_bins(ORDERS, bins, 2)
    assert (names(choice), choice.cost) == (["Small", "Large"], 20 * unit)
    assert choice.is_optimal


def test_the_same_call_gives_the_same_choice():
    rng = random.Random(1)
    items = [
        Item(f"{n}", *(rng.randint(2, 9) for _ in range(3)), rng.randint(0, 5))
        for n in range(12)
    ]
    orders = [rng.choices(items, k=rng.randint(1, 5)) for _ in range(12)]
    bins = [Bin(f"{n}", 8 + n, 9 + n % 3, 10, 20, cost=3 + n * n % 7) for n in range(8)]
    choice = choose_bins(orders, bins, 3)
    assert choose_bins(orders, bins, 3) == choice
    assert choice.check() == []


def test_equal_orders_keep_their_own_items():
    pen, cup = Item("Pen", 1, 1, 10), Item("Cup", 5, 5, 5)
    big = Item("Rod", 50, 5, 5)
    orders = [[pen, cup], [cup, pen], [big, pen], [pen, big], [Item("Cup", 5, 5, 5)]]
    choice = choose_bins(orders, BINS, 2)
    assert [result.items for result in choice.results] == list(map(tuple, orders))
    assert choice.orders == tuple(map(tuple, orders))
    assert choice.incomplete == (2, 3)
    assert choice.check() == []


def test_iterators_are_accepted():
    orders = (iter(order) for order in ORDERS)
    assert choose_bins(orders, iter(BINS), 2) == choose_bins(ORDERS, BINS, 2)


# Each option changes the choice


def cube(name, group=None, weight=0, **options):
    return Item(name, 10, 10, 10, weight, group=group, **options)


ONE = Bin("One", 10, 10, 10, cost=3)
TWO = Bin("Two", 20, 10, 10, cost=4)


def test_min_support_changes_the_choice():
    plank = Item("Plank", 20, 10, 10, rotations=Rotation.WHD, stackable=False)
    bins = [Bin("Tall", 20, 20, 10, cost=3), Bin("Long", 30, 10, 10, cost=5)]
    # In the tall one, the plank has to be over the mug, which is only half of it.
    assert names(choose_bins([[MUG, plank]], bins, 1)) == ["Tall"]
    choice = choose_bins([[MUG, plank]], bins, 1, min_support=0.8)
    assert (names(choice), choice.cost) == (["Long"], 5)
    assert choice.results[0].min_support == Decimal("0.8")


def test_apart_changes_the_choice():
    order = [cube("Milk", "food"), cube("Soap", "cleaning")]
    assert names(choose_bins([order], [ONE, TWO], 1)) == ["Two"]
    choice = choose_bins([order], [ONE, TWO], 1, apart=[("food", "cleaning")])
    assert (choice.uses, choice.cost, choice.is_optimal) == ({ONE: 2}, 6, True)


def test_together_changes_the_choice():
    order = [cube("Leg", "table")] * 2
    cheap = Bin("Cheap", 10, 10, 10, cost=1)
    assert names(choose_bins([order], [cheap, TWO], 1)) == ["Cheap"]
    choice = choose_bins([order], [cheap, TWO], 1, together=["table"])
    assert (choice.uses, choice.cost, choice.is_optimal) == ({TWO: 1}, 4, True)


def test_only_in_changes_the_choice():
    assert names(choose_bins([[MUG]], [ONE, TWO], 1)) == ["One"]
    ice = cube("Ice cream", only_in="Two")
    choice = choose_bins([[ice]], [ONE, TWO], 1)
    assert (names(choice), choice.is_optimal) == (["Two"], True)


def test_max_weight_changes_the_choice():
    bins = [Bin("Weak", 10, 10, 10, 4, cost=1), Bin("Strong", 10, 10, 10, 9, cost=2)]
    assert names(choose_bins([[cube("Tin", weight=4)]], bins, 1)) == ["Weak"]
    choice = choose_bins([[cube("Tin", weight=5)]], bins, 1)
    assert (names(choice), choice.is_optimal) == (["Strong"], True)


def test_candidates_can_have_shelves_and_blocked_zones():
    glass = cube("Glass", stackable=False)
    rack = Bin("Rack", 10, 21, 10, cost=3, shelves=[Shelf(10, 1)])
    plain = Bin("Plain", 10, 21, 10, cost=2)
    choice = choose_bins([[glass] * 2], [plain, rack], 1)
    assert (choice.uses, choice.cost) == ({rack: 1}, 3)

    half = Bin("Half", 20, 10, 10, cost=3, blocked=[Space((0, 0, 0), (10, 10, 10))])
    choice = choose_bins([[MUG] * 2], [half, TWO], 1)
    assert names(choice) == ["Two"]
    assert choose_bins([[MUG] * 2], [half], 1).uses == {half: 2}


# The time limit


def test_the_incomplete_orders_do_not_go_over_the_time_limit(monkeypatch):
    calls = []

    def watch(problem, time_limit, effort, deadline):
        calls.append((effort, deadline))
        return solve_problem(problem, time_limit, effort, deadline)

    monkeypatch.setattr("py3dbp.packing.solve", watch)
    rng = random.Random(4)
    parts = [
        Item(f"part-{n}", *(rng.randint(5, 20) for _ in range(3))) for n in range(60)
    ]
    boxes = [
        Bin("a", 30, 25, 22, cost=3),
        Bin("b", 37, 33, 28, cost=5),
        Bin("c", 45, 30, 30, cost=7),
    ]
    orders = [parts, parts[::2], parts[1::3], [*parts, Item("huge", 99, 99, 99)]]

    choice = choose_bins(orders, boxes, 2, time_limit=4)
    assert choice.incomplete == (3,)
    first_effort, _ = calls[0]
    last_effort, deadline = calls[-1]  # the incomplete order, when the time is over
    assert deadline is not None
    assert last_effort == first_effort < max(effort for effort, _ in calls)


def test_a_time_limit_gives_a_valid_choice():
    choice = choose_bins(ORDERS, BINS, 2, time_limit=5)
    assert (names(choice), choice.cost) == (["Small", "Large"], 20)
    assert choice.is_optimal
    assert choice.check() == []


def test_the_first_choice_always_finishes():
    choice = choose_bins(ORDERS, BINS, 2, time_limit=1e-9)
    assert choice.check() == []
    assert choice.incomplete == ()
    assert 1 <= len(choice.bins) <= 2


def test_the_first_choice_has_orders_that_need_two_sizes():
    order = [cube("Ice cream", only_in="One"), cube("Soap", only_in="Two")]
    choice = choose_bins([order], [ONE, TWO], 2, time_limit=1e-9)
    assert (names(choice), choice.incomplete) == (["One", "Two"], ())


# Mistakes


@pytest.mark.parametrize(
    ("sizes", "message"),
    [
        (0, "sizes must be 1 or more, got 0"),
        (-1, "sizes must be 1 or more, got -1"),
        (True, "sizes must be a whole number, got True"),
        (2.5, "sizes must be a whole number, got 2.5"),
        ("2", "sizes must be a whole number, got '2'"),
        (None, "sizes must be a whole number, got None"),
    ],
)
def test_sizes_is_a_whole_number(sizes, message):
    with pytest.raises(ValueError) as error:
        choose_bins(ORDERS, BINS, sizes)
    assert str(error.value) == f"choose_bins(): {message}"


def test_a_candidate_is_empty():
    used = Bin("Used", 20, 10, 10, fixed=[Placement(MUG, (0, 0, 0))])
    with pytest.raises(ValueError) as error:
        choose_bins(ORDERS, [*BINS, used], 1)
    message = "choose_bins(): Used has fixed items, and it must be new"
    assert str(error.value) == message


@pytest.mark.parametrize(
    ("orders", "bins", "message"),
    [
        ([MUG], BINS, r"choose_bins\(\): each order is a list of items, got Item\("),
        ([[MUG, SMALL]], BINS, r"expected Item objects, got Bin\("),
        ([["mug"]], BINS, "expected Item objects, got 'mug'"),
        ([[["mug"]]], BINS, r"expected Item objects, got \['mug'\]"),
        (ORDERS, [MUG], r"expected Bin objects, got Item\("),
        (ORDERS, [BINS], r"expected Bin objects, got \[Bin\("),
    ],
)
def test_orders_and_candidates_have_the_right_objects(orders, bins, message):
    with pytest.raises(TypeError, match=f"^{message}"):
        choose_bins(orders, bins, 1)


def test_the_stops_change_the_choice():
    """What goes out first cannot be under what stays, so it needs a wider bin."""
    glass = {"stackable": False, "rotations": Rotation.WHD}
    high = Bin("High", 10, 20, 10, cost=1, door=Door.FRONT)
    wide = Bin("Wide", 20, 10, 10, cost=1.5, door=Door.FRONT)
    first = Item("first", 10, 10, 10, stop=1, rotations=Rotation.WHD)
    for stop, bins, cost in ((1, ["High"], 1), (2, ["Wide"], 1.5)):
        order = [first, Item("glass", 10, 10, 10, stop=stop, **glass)]
        choice = choose_bins([order], [high, wide], 1)
        assert (names(choice), choice.cost) == (bins, cost)


@pytest.mark.parametrize(
    ("order", "message"),
    [
        ([MUG, Item("lamp", 1, 1, 1, stop=1)], "lamp has a stop and Mug does not"),
        ([Item("lamp", 1, 1, 1, stop=1)], "the items have a stop, so Small needs a"),
    ],
)
def test_the_stops_have_the_messages_of_pack(order, message):
    with pytest.raises(ValueError, match=re.escape(f"choose_bins(): {message}")):
        choose_bins([[MUG], order], BINS, 1)


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"min_support": 1.1}, "min_support cannot be over 1, got 1.1"),
        ({"min_support": -1}, "min_support cannot be negative, got -1"),
        ({"time_limit": 0}, "time_limit must be greater than 0, got 0"),
        ({"apart": [("a",)]}, "each pair of apart needs two groups, got ('a',)"),
        (
            {"apart": [("a", "a")], "together": ["a"]},
            "the group 'a' cannot be together and apart from itself",
        ),
    ],
)
def test_the_options_have_the_messages_of_pack(options, message):
    for name, call in (
        ("choose_bins()", lambda: choose_bins([[MUG]], BINS, 1, **options)),
        ("pack()", lambda: pack([MUG], BINS, **options)),
    ):
        with pytest.raises(ValueError) as error:
            call()
        assert str(error.value) == f"{name}: {message}"


# Plain values


def test_the_plain_values_have_everything():
    strong = Bin("Strong", 10, 10, 10, 5, cost="0.5")
    choice = choose_bins([[MUG], [Item("Rod", 50, 5, 5)]], [strong, LARGE], 2)
    plain = json.loads(json.dumps(choice.to_dict()))
    results = plain.pop("results")
    assert plain == {
        "sizes": 2,
        "is_optimal": True,
        "cost": 0.5,
        "incomplete": [1],
        "bins": [
            {
                "name": "Strong",
                "width": 10,
                "height": 10,
                "depth": 10,
                "max_weight": 5,
                "cost": 0.5,
                "door": None,
                "balance": None,
                "axles": [],
                "uses": 1,
            }
        ],
    }
    assert results == [result.to_dict() for result in choice.results]


# The check, on choices changed by hand


def test_the_check_finds_a_wrong_result():
    choice = choose_bins(ORDERS, BINS, 2)
    first, *others = choice.results
    lost = replace(first, bins=())
    assert replace(choice, results=(lost, *others)).check() == [
        "order 0: item Mug: 1 given, but 0 in the result",
        "order 0: it costs less than its bound of 2",
    ]


def test_the_check_finds_a_size_that_was_not_chosen():
    choice = choose_bins(ORDERS, BINS, 2)
    other = pack([MUG] * 2, [MEDIUM])
    results = (*choice.results[:4], other, *choice.results[5:])
    assert replace(choice, results=results).check() == [
        "order 4: bin Medium: it was not chosen"
    ]


def test_the_check_finds_a_size_that_is_not_a_candidate():
    choice = choose_bins(ORDERS, BINS, 2)
    assert replace(choice, candidates=(MEDIUM, LARGE)).check() == [
        "bin Small: it is not one of the candidates"
    ]


def test_the_check_finds_too_many_sizes():
    choice = choose_bins(ORDERS, BINS, 2)
    assert replace(choice, sizes=1).check() == ["1 sizes asked for, but 2 given"]


def test_the_check_finds_a_result_of_another_order():
    choice = choose_bins(ORDERS, BINS, 2)
    results = choice.results
    message = "its result is for other items"
    assert replace(choice, results=results[::-1]).check() == [
        f"order {n}: {message}" for n in (0, 1, 2, 4, 5, 6)
    ]
    assert replace(choice, results=results[:-1]).check() == [
        "7 orders given, but 6 results"
    ]


def test_the_check_finds_a_size_without_use_or_repeated():
    choice = choose_bins(ORDERS, BINS, 2)
    assert replace(choice, sizes=3, bins=tuple(BINS)).check() == [
        "bin Medium: no complete order needs it"
    ]
    problems = replace(choice, sizes=3, bins=(SMALL, SMALL, LARGE)).check()
    assert problems == ["bin Small: it is 2 times in the choice"]


def test_a_wrong_choice_is_never_returned(monkeypatch):
    def solve_badly(*_):
        both = tuple(Placed(0, 0, 0, 0, 1, 1, 1) for _ in range(2))
        return (Load(0, both),), Bounds(volume=2, cost=1)

    monkeypatch.setattr("py3dbp.packing.solve", solve_badly)
    with pytest.raises(PackingError, match="order 0: .* overlaps"):
        choose_bins([[MUG] * 2], [LARGE], 1)


# Against brute force


def make_choice_case(seed):
    """Return a tiny case that can be solved with every group of sizes."""
    rng = random.Random(seed)
    with_rules = rng.random() < 0.35
    with_groups = rng.random() < 0.4
    longest = rng.choice((2, 3, 3))

    bins = []
    for n in range(rng.randint(2, 4)):
        size = [rng.randint(1, longest) for _ in range(3)]
        things = {}
        if rng.random() < 0.2:
            shelf = Shelf(rng.randrange(size[1]), 1, rng.choice((None, 1, 3)))
            things["shelves"] = [shelf]
        if rng.random() < 0.1:
            corner = [rng.randrange(side) for side in size]
            things["blocked"] = [Space(corner, (1, 1, 1))]
        max_weight = rng.choice((None, None, rng.randint(0, 6)))
        cost = rng.randint(0, 4)
        bins.append(Bin(f"bin-{n}", *size, max_weight, cost=cost, **things))

    items = [
        Item(
            f"item-{n}",
            *(rng.choice((1, 1, 2, 2, longest)) for _ in range(3)),
            weight=rng.randint(0, 3),
            rotations=rng.choice((tuple(Rotation), UPRIGHT_ROTATIONS, Rotation.WHD)),
            stackable=not with_rules or rng.random() < 0.7,
            max_weight_on_top=rng.choice((None, 0, 1, 2)) if with_rules else None,
            group=rng.choice(("x", "y", None)) if with_groups else None,
            only_in=rng.choice((None, None, None, ("bin-0", "bin-1"), "bin-2"))
            if with_groups
            else None,
        )
        for n in range(rng.randint(1, 4))
    ]
    orders = [rng.choices(items, k=rng.randint(1, 3)) for _ in range(rng.randint(1, 4))]

    options = {}
    if with_groups:
        options = rng.choice(
            (
                {},
                {"apart": [("x", "y")]},
                {"apart": [("x", "x")], "together": ["y"]},
                {"together": ["x", "y"]},
            )
        )
    if with_rules:
        options["min_support"] = rng.choice((0, 0.5, 0.75, 1))
    return orders, bins, rng.randint(1, 3), options


def compare_with_all_the_groups(seed, **limits):
    """Count what is wrong, or not so good, in the choice of a random case."""
    orders, bins, sizes, options = make_choice_case(seed)
    choice = choose_bins(orders, bins, sizes, **options, **limits)
    support = Fraction(options.get("min_support", 0))
    groups = {name: options.get(name, ()) for name in ("apart", "together")}

    @cache
    def get_cost(order, group):
        """Return the lowest cost of a complete order, or None if it cannot be."""
        copies = [bin for bin in group for _ in order]
        costs = solve(order, copies, min_support=support, **groups)
        return costs.get(sum(int(item.volume) for item in order))

    def get_value(group):
        costs = [get_cost(tuple(order), group) for order in orders]
        known = [cost for cost in costs if cost is not None]
        return len(costs) - len(known), sum(known), len(group)

    best = min(
        get_value(group)
        for size in range(min(sizes, len(bins)) + 1)
        for group in combinations(bins, size)
    )
    value = len(choice.incomplete), choice.cost, len(choice.bins)
    lowest = [get_cost(tuple(order), choice.bins) for order in orders]
    return Counter(
        {
            "cases": 1,
            "impossible": value[:2] < get_value(choice.bins)[:2],
            "false proofs": choice.is_optimal and value[:2] != best[:2],
            "false bounds": sum(
                cost is not None and result.cost_bound > cost
                for result, cost in zip(choice.results, lowest, strict=True)
            ),
            "unproved": not choice.is_optimal,
            "missed": value[:2] > best[:2],
            "too many sizes": value[:2] == best[:2] and value[2] > best[2],
        }
    )


def test_it_is_never_wrong_without_time():
    found = Counter()
    for seed in range(60):
        found.update(compare_with_all_the_groups(seed, time_limit=1e-9))
    assert found["cases"] == 60
    assert not found["impossible"] + found["false proofs"] + found["false bounds"]


@pytest.mark.parametrize("start", range(4))
def test_it_agrees_with_all_the_groups(start):
    found = Counter()
    for seed in range(start * 60, start * 60 + 60):
        found.update(compare_with_all_the_groups(seed))
        assert not found["impossible"], seed
        assert not found["false proofs"], seed
        assert not found["false bounds"], seed
    assert found["cases"] == 60
    assert found["missed"] <= 1
    assert found["too many sizes"] <= 1
    assert found["unproved"] <= 12
