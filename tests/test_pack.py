"""The whole library, through its public functions."""

import json
import random
from decimal import Decimal

import pytest

from py3dbp import (
    UPRIGHT_ROTATIONS,
    Bin,
    Goal,
    Item,
    PackedBin,
    PackingError,
    Placement,
    Rotation,
    find_bin_problems,
    find_problems,
    pack,
)
from py3dbp._search.bounds import Bounds
from py3dbp._search.problem import Load, Placed


def cube(name, side=1, weight=0, **options):
    return Item(name, side, side, side, weight, **options)


def names(items):
    return sorted(item.name for item in items)


def test_items_that_fill_a_bin_are_packed_and_proved():
    items = [Item(f"half {n}", 10, 5, 10) for n in range(2)]
    result = pack(items, [Bin("box", 10, 10, 10)] * 3)

    assert result.is_valid
    assert result.is_optimal
    assert result.bins_used == result.cost_bound == 1
    assert result.unplaced == ()
    assert result.bins[0].volume_usage == 1


def test_nothing_to_pack():
    result = pack([], [Bin("box", 1, 1, 1)])

    assert (result.bins, result.unplaced) == ((), ())
    assert result.is_optimal


def test_without_bins_nothing_is_placed():
    item = cube("a")
    result = pack([item], [])

    assert result.unplaced == (item,)
    assert result.is_optimal  # no other plan can do more


def test_items_that_fit_in_no_bin_are_reported():
    big, small, heavy = cube("big", 5), cube("small"), cube("heavy", 1, 9)
    result = pack([big, small, heavy], [Bin("box", 2, 2, 2, 3)])

    assert result.unplaced == (big, heavy)
    assert not result.is_complete
    assert result.is_optimal


def test_the_smallest_box_that_holds_everything_is_chosen():
    bins = [Bin("large", 9, 9, 9), Bin("small", 2, 2, 2), Bin("medium", 4, 4, 4)]
    result = pack([cube(str(n), 2) for n in range(5)], bins)

    assert [packed.bin.name for packed in result.bins] == ["medium"]


def test_the_lowest_cost_wins_over_fewer_bins():
    bins = [Bin("large", 2, 1, 1, cost=5), *[Bin("small", 1, 1, 1, cost="2.25")] * 2]
    result = pack([cube("a"), cube("b")], bins)

    assert [packed.bin.name for packed in result.bins] == ["small", "small"]
    assert result.cost == result.cost_bound == Decimal("4.5")
    assert result.is_optimal


def test_a_bin_that_costs_nothing_can_be_used():
    result = pack([cube("a")], [Bin("box", 1, 1, 1), Bin("free", 1, 1, 1, cost=0)])

    assert result.bins[0].bin.name == "free"
    assert result.cost == 0
    assert result.is_optimal


def test_fill_bin_uses_only_the_bin_that_holds_more():
    bins = [Bin("small", 2, 1, 1), Bin("large", 3, 1, 1), Bin("other", 2, 1, 1)]
    result = pack([cube(str(n)) for n in range(5)], bins, goal=Goal.FILL_BIN)

    assert [packed.bin.name for packed in result.bins] == ["large"]
    assert len(result.unplaced) == 2
    assert result.is_optimal


def test_a_goal_can_be_given_by_its_value():
    assert pack([], [], goal="fill_bin").goal is Goal.FILL_BIN
    with pytest.raises(ValueError, match="nothing"):
        pack([], [], goal="nothing")


def test_the_best_choice_of_items_is_found():
    # The longest item first would leave 1 of 6 empty.
    items = [
        Item(str(side), side, 1, 1, rotations=[Rotation.WHD]) for side in (5, 3, 3)
    ]
    result = pack(items, [Bin("box", 6, 1, 1)])

    assert names(result.unplaced) == ["5"]
    assert result.is_optimal


def test_sizes_are_exact():
    three = [Item(str(n), 0.1, 1, 1) for n in range(3)]
    assert pack(three, [Bin("box", 0.3, 1, 1)]).is_complete
    assert not pack(three, [Bin("box", "0.29999999999999999999", 1, 1)]).is_complete


def test_weights_are_exact():
    items = [cube(str(n), 1, 0.1) for n in range(3)]
    assert pack(items, [Bin("box", 9, 9, 9, 0.3)]).is_complete
    assert len(pack(items, [Bin("box", 9, 9, 9, "0.2999")]).unplaced) == 1


def test_only_the_allowed_rotations_are_used():
    pole = Item("pole", 1, 5, 1, rotations=UPRIGHT_ROTATIONS)
    assert not pack([pole], [Bin("flat", 5, 1, 5)]).is_complete

    result = pack([Item("pole", 1, 5, 1)], [Bin("flat", 5, 1, 5)])
    assert result.bins[0].placements[0].size[1] == 1


def test_min_support_keeps_items_from_floating():
    # Nothing can be above the top, so it goes on the leg, which holds half of it.
    items = [
        Item("leg", 1, 1, 1),
        Item("top", 2, 1, 1, rotations=[Rotation.WHD], stackable=False),
    ]
    bins = [Bin("box", 2, 2, 1)]
    assert pack(items, bins).is_complete
    assert pack(items, bins, min_support=0.5).is_complete
    assert not pack(items, bins, min_support=0.51).is_complete


def test_a_wrong_result_is_never_returned(monkeypatch):
    def solve_badly(problem, time_limit):
        both = tuple(Placed(0, 0, 0, 0, 1, 1, 1) for _ in range(2))
        return (Load(0, both),), Bounds(volume=2, cost=1)

    monkeypatch.setattr("py3dbp.packing.solve", solve_badly)
    with pytest.raises(PackingError, match="overlaps"):
        pack([cube("a"), cube("b")], [Bin("box", 2, 2, 2)])


@pytest.mark.parametrize("value", [-0.1, 1.1, "x", float("nan")])
def test_a_wrong_min_support_is_rejected(value):
    with pytest.raises(ValueError, match="min_support"):
        pack([], [], min_support=value)


def test_fragile_items_go_on_top():
    items = [cube("glass", 1, 1, stackable=False), cube("brick", 1, 9)]
    result = pack(items, [Bin("box", 1, 2, 1)])
    top = max(result.bins[0].placements, key=lambda placement: placement.position[1])

    assert top.item.name == "glass"


def test_the_weight_on_top_is_respected():
    items = [
        cube("weak", 1, 1, max_weight_on_top=1),
        cube("light", 1, 1, max_weight_on_top=0),
        cube("strong", 1, 9),
    ]
    result = pack(items, [Bin("box", 1, 3, 1)], min_support=1)
    placements = sorted(result.bins[0].placements, key=lambda p: p.position[1])

    assert [p.item.name for p in placements] == ["strong", "weak", "light"]


def test_the_input_does_not_change_and_can_be_reused():
    items = [cube(str(n)) for n in range(4)]
    bins = [Bin("box", 2, 1, 1)] * 2
    before = repr((items, bins))

    assert pack(iter(items), iter(bins)) == pack(items, bins)
    assert repr((items, bins)) == before


def test_wrong_things_are_rejected():
    with pytest.raises(TypeError, match="Item"):
        pack([Bin("box", 1, 1, 1)], [])
    with pytest.raises(TypeError, match="Bin"):
        pack([], [cube("a")])


def test_time_limit_must_be_positive():
    with pytest.raises(ValueError, match="time_limit"):
        pack([], [], time_limit=0)


def make_random_case(seed):
    rng = random.Random(seed)
    items = []
    for n in range(rng.randint(1, 14)):
        sides = [rng.randint(1, 8) / rng.choice([1, 2, 10]) for _ in range(3)]
        options = {}
        if rng.random() < 0.2:
            options["stackable"] = False
        if rng.random() < 0.3:
            options["max_weight_on_top"] = rng.randint(0, 9)
        if rng.random() < 0.3:
            options["rotations"] = UPRIGHT_ROTATIONS
        items.append(Item(str(n), *sides, rng.randint(0, 5), **options))
    bins = [
        Bin(
            f"bin {n}",
            *(rng.randint(2, 9) for _ in range(3)),
            rng.choice([None, 10, 30]),
            cost=rng.choice([1, 1, 2.5]),
        )
        for n in range(rng.randint(1, 4))
    ]
    options = {
        "goal": rng.choice(list(Goal)),
        "min_support": rng.choice([0, 0, 0.5, 1]),
    }
    return items, bins, options


@pytest.mark.parametrize("seed", range(40))
def test_random_results_are_correct_and_repeatable(seed):
    items, bins, options = make_random_case(seed)
    result = pack(items, bins, **options)

    assert find_problems(result) == []
    assert result.cost >= result.cost_bound
    assert result.placed_volume <= result.volume_bound
    assert pack(items, bins, **options) == result
    json.dumps(result.to_dict())


@pytest.mark.parametrize("seed", range(5))
def test_a_time_limit_never_makes_the_result_wrong(seed):
    items, bins, options = make_random_case(seed + 100)
    result = pack(items, bins, time_limit=0.2, **options)

    assert find_problems(result) == []
    assert result.cost >= result.cost_bound


@pytest.mark.parametrize("seed", range(40))
def test_no_bound_contradicts_a_plan_that_exists(seed):
    """The items come from cutting whole bins, so those bins are enough."""
    rng = random.Random(seed)
    number = rng.randint(1, 3)
    bin = Bin("bin", 0.8, 1, 0.9, cost=2.5)
    pieces = [(8, 10, 9)] * number
    for _ in range(rng.randint(2, 12)):
        size = pieces.pop(rng.randrange(len(pieces)))
        axis = rng.randrange(3)
        cut = rng.randint(1, max(1, size[axis] - 1))
        for part in (cut, size[axis] - cut):
            if part:
                pieces.append((*size[:axis], part, *size[axis + 1 :]))
    items = [
        Item(str(n), *(Decimal(side) / 10 for side in size))
        for n, size in enumerate(pieces)
    ]
    assert sum(item.volume for item in items) == number * bin.volume

    result = pack(items, [bin] * 5)

    assert result.volume_bound == number * bin.volume
    assert result.cost_bound == number * bin.cost  # they are full, so never fewer
    assert not result.is_optimal or result.bins_used == number


@pytest.mark.parametrize("seed", range(5))
def test_more_time_is_never_worse(seed):
    rng = random.Random(seed)
    items = [Item(str(n), *(rng.randint(2, 9) for _ in range(3))) for n in range(25)]
    bins = [Bin("small", 12, 10, 10, cost=2), Bin("large", 15, 15, 15, cost=5)] * 9
    fast, slow = pack(items, bins), pack(items, bins, time_limit=1.5)

    assert slow.placed_volume >= fast.placed_volume
    assert slow.cost <= fast.cost


@pytest.mark.parametrize("goal", Goal)
def test_nothing_false_is_proved_when_a_plan_needs_a_position_between_units(goal):
    """The plank only fits half a unit to the right, where the search does not look."""
    fixed = [Rotation.WHD]
    left = Item("left", 2, 1, 1, rotations=fixed, max_weight_on_top=3)
    right = Item("right", 1, 1, 1, rotations=fixed, max_weight_on_top=2)
    plank = Item("plank", 3, 1, 1, 5, rotations=fixed, stackable=False)
    bin = Bin("bin", 3.5, 2, 1)
    positions = {left: ("0", "0"), right: ("2.5", "0"), plank: ("0.5", "1")}
    known = PackedBin(
        bin,
        tuple(
            Placement(item, (Decimal(x), Decimal(y), Decimal(0)), Rotation.WHD)
            for item, (x, y) in positions.items()
        ),
    )
    assert find_bin_problems(known, 0.8) == []

    result = pack([left, right, plank], [bin] * 2, goal=goal, min_support=0.8)

    assert result.volume_bound >= known.used_volume
    assert result.cost_bound <= 1
    assert not result.is_optimal or result.placed_volume == known.used_volume
