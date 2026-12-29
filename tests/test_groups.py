"""Items that go together, apart, or only in some bins."""

import json
import random
import re
from collections import Counter
from dataclasses import replace

import pytest
from brute_force import fill_a_bit, make_random_case, solve

from py3dbp import Bin, Goal, Item, PackedBin, Placement, Rotation, pack

A, B = Bin("A", 10, 10, 10), Bin("B", 10, 10, 10)


def half(name, group=None, **options):
    """Return an item that takes half of A or B."""
    return Item(name, 10, 5, 10, rotations=Rotation.WHD, group=group, **options)


def where(result):
    """Return the bin of each item, in order."""
    return sorted(
        (p.item.name, packed.bin.name)
        for packed in result.bins
        for p in packed.placements
    )


# The model


def test_an_item_has_a_group_and_its_bins():
    item = Item("a", 1, 1, 1, group="food", only_in=["A", "B"])
    assert (item.group, item.only_in) == ("food", ("A", "B"))
    assert Item("a", 1, 1, 1, only_in="A").only_in == ("A",)
    plain = Item("a", 1, 1, 1)
    assert (plain.group, plain.only_in) == (None, None)
    assert len({item, plain, Item("a", 1, 1, 1, group="food")}) == 3


def test_only_in_needs_some_name():
    with pytest.raises(ValueError, match="a: only_in needs one or more names"):
        Item("a", 1, 1, 1, only_in=[])


@pytest.mark.parametrize("options", [{"group": 3}, {"only_in": [A]}])
def test_groups_and_names_are_texts(options):
    with pytest.raises(TypeError, match="a: .* must be text"):
        Item("a", 1, 1, 1, **options)


# Apart


def test_groups_apart_never_share_a_bin():
    items = [half("milk", "food"), half("soap", "cleaning")]
    for pair in (("food", "cleaning"), ["cleaning", "food"]):
        result = pack(items, [A, B], apart=[pair])
        assert result.bins_used == 2
        assert result.is_complete
        assert result.is_optimal

    result = pack(items, [A], apart=[("food", "cleaning")])
    assert len(result.unplaced) == 1
    assert result.is_optimal
    assert pack(items, [A, B]).bins_used == 1


def test_a_group_apart_from_itself_has_one_per_bin():
    result = pack([half("glass", "glass")] * 3, [A, B], apart=[("glass", "glass")])
    assert [len(packed.placements) for packed in result.bins] == [1, 1]
    assert len(result.unplaced) == 1
    assert result.is_optimal


def test_many_items_apart():
    names = ("food", "cleaning", "paint")
    items = [Item(n, 3, 3, 3, 1, group=n) for n in names for _ in range(30)]
    result = pack(items, [A, B] * 4, apart=[("food", "cleaning"), ("paint", "food")])
    assert result.is_complete
    assert result.is_valid
    assert result.bins_used <= 5


# Together


def test_a_group_together_is_all_in_or_all_out():
    kit = [half("kit", "kit")] * 3
    result = pack(kit, [A, B], together=["kit"])
    assert result.unplaced == tuple(kit)
    assert result.is_optimal
    assert pack(kit, [A, B]).is_complete


def test_a_group_together_shares_a_bin():
    items = [half("a"), half("kit", "kit"), half("b"), half("kit", "kit")]
    result = pack(items, [A, B], together="kit")
    assert result.is_complete
    kits = [bin for name, bin in where(result) if name == "kit"]
    assert len(set(kits)) == 1


def test_many_groups_together():
    items = [
        Item(f"{n}", 2 + n % 3, 3, 4, 1, group=f"order {n % 12}") for n in range(72)
    ]
    groups = [f"order {n}" for n in range(12)]
    result = pack(items, [Bin("box", 12, 12, 12)] * 9, together=groups, min_support=0.7)
    assert result.is_complete
    assert result.is_valid
    assert result.bins_used <= 3


# Only in some bins


def test_an_item_goes_only_in_its_bins():
    assert where(pack([half("a", only_in=["B"])], [A, B])) == [("a", "B")]
    result = pack([half("a", only_in=["C"])], [A, B])
    assert result.unplaced
    assert result.is_optimal


def test_only_in_changes_the_bins_that_are_needed():
    items = [half("a", only_in="A"), half("b", only_in="B")]
    result = pack(items, [A, B])
    assert where(result) == [("a", "A"), ("b", "B")]
    assert result.is_optimal


# With fixed items


def test_a_fixed_item_counts_for_apart():
    fixed = [Placement(half("milk", "food"), (0, 0, 0))]
    bins = [Bin("A", 10, 10, 10, fixed=fixed), B]
    result = pack([half("soap", "cleaning")], bins, apart=[("food", "cleaning")])
    assert where(result) == [("soap", "B")]
    result = pack([half("milk", "food")], bins[:1], apart=[("food", "food")])
    assert result.unplaced


def test_a_group_together_goes_where_one_is_fixed():
    fixed = [Placement(half("kit", "kit"), (0, 0, 0))]
    bins = [B, Bin("A", 10, 10, 10, fixed=fixed)]
    assert where(pack([half("kit", "kit")], bins, together=["kit"])) == [("kit", "A")]
    kit = [half("kit", "kit")] * 2
    assert pack(kit, bins, together=["kit"]).unplaced == tuple(kit)


def test_only_in_is_not_asked_of_fixed_items():
    fixed = [Placement(half("a", only_in="B"), (0, 0, 0))]
    result = pack([half("b")], [Bin("A", 10, 10, 10, fixed=fixed)])
    assert result.is_complete
    assert result.is_valid


# Mistakes


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"apart": [("a",)]}, "each pair of apart needs two groups"),
        ({"apart": [("a", "b", "c")]}, "each pair of apart needs two groups"),
        ({"apart": ["ab"]}, "each pair of apart needs two groups"),
        (
            {"apart": [("a", "a")], "together": ["a"]},
            "the group 'a' cannot be together and apart from itself",
        ),
    ],
)
def test_each_mistake_has_its_message(options, message):
    with pytest.raises(ValueError, match=message):
        pack([half("x", "a")], [A], **options)


def test_a_group_together_cannot_be_fixed_in_two_bins():
    fixed = [Placement(half("kit", "kit"), (0, 0, 0))]
    bins = [Bin(name, 10, 10, 10, fixed=fixed) for name in "AB"]
    with pytest.raises(ValueError, match="the group 'kit' is fixed in 2 bins"):
        pack([half("x")], bins, together=["kit"])


def test_groups_that_no_item_has_are_not_a_mistake():
    result = pack([half("a")], [A], apart=[("x", "y")], together=["z"])
    assert result.is_complete
    assert (result.apart, result.together) == ((("x", "y"),), ("z",))


# The check, on results changed by hand


def swap(result, *contents):
    """Return the result with other items in its bins, one bin after another."""
    bins = tuple(
        PackedBin(
            bin,
            tuple(Placement(item, (0, 5 * n, 0)) for n, item in enumerate(content)),
        )
        for bin, content in zip(result.given_bins, contents, strict=False)
        if content
    )
    placed = Counter(item for content in contents for item in content)
    unplaced = tuple((Counter(result.items) - placed).elements())
    return replace(result, bins=bins, unplaced=unplaced, cost_bound=0)


def test_the_check_finds_each_broken_rule():
    milk, soap = half("milk", "food"), half("soap", "cleaning")
    result = pack([milk, soap], [A, B], apart=[("cleaning", "food")])
    assert swap(result, [milk], [soap]).check() == []
    assert swap(result, [milk, soap]).check() == [
        "bin 1 (A): it has items of 'cleaning' and 'food', which go apart"
    ]

    glass = half("glass", "glass")
    result = pack([glass] * 2, [A, B], apart=[("glass", "glass")])
    assert swap(result, [glass, glass]).check() == [
        "bin 1 (A): it has 2 items of 'glass', which go apart"
    ]

    kit = half("kit", "kit")
    result = pack([kit] * 2, [A, B], together=["kit"])
    message = "the items of 'kit' are not all in the same bin"
    assert swap(result, [kit], [kit]).check() == [message]
    assert swap(result, [kit]).check() == [message]
    assert swap(result).check() == []

    cold = half("cold", only_in="B")
    result = pack([cold], [A, B])
    assert swap(result, [cold]).check() == [
        "bin 1 (A): cold at (0, 0, 0) cannot go in this bin"
    ]


def test_the_check_counts_the_fixed_items():
    kit, soap = half("kit", "kit"), half("soap", "cleaning")
    with_kit = Bin("A", 10, 10, 10, fixed=[Placement(kit, (0, 5, 0))])
    result = pack([kit], [with_kit, B], together=["kit"])
    assert swap(result, [], [kit]).check() == [
        "the items of 'kit' are not all in the same bin"
    ]
    result = pack([soap], [with_kit, B], apart=[("kit", "cleaning")])
    assert swap(result, [soap]).check() == [
        "bin 1 (A): it has items of 'kit' and 'cleaning', which go apart"
    ]


def test_the_plain_values_have_the_rules():
    items = [half("a", "x", only_in=["A"])]
    result = pack(items, [A], apart=[("x", "y")], together=["x"])
    plain = json.loads(json.dumps(result.to_dict()))
    assert plain["apart"] == [["x", "y"]]
    assert plain["together"] == ["x"]
    item = plain["bins"][0]["placements"][0]["item"]
    assert (item["group"], item["only_in"]) == ("x", ["A"])


# Against brute force


def make_case(seed, with_rules):
    rng = random.Random(seed)
    items, bins, goal, support = make_random_case(rng, with_rules)
    names = ("x", "y", "z", None)
    changed = {}
    for item in items:
        if item not in changed:
            changed[item] = Item(
                item.name,
                *item.size,
                item.weight,
                rotations=item.rotations,
                stackable=item.stackable,
                max_weight_on_top=item.max_weight_on_top,
                group=rng.choice(names),
                only_in=rng.choice((None, None, None, "bin-0", "bin-1")),
            )
    items = [changed[item] for item in items]
    groups = {
        "apart": [rng.choices("xyz", k=2) for _ in range(rng.choice((0, 1, 2)))],
        "together": rng.sample("xyz", rng.choice((0, 1, 1))),
    }
    if rng.random() < 0.3:
        bins = [fill_a_bit(rng, bin, with_rules, False) for bin in bins]
        bins = [
            Bin(
                bin.name,
                *bin.size,
                bin.max_weight,
                cost=bin.cost,
                fixed=[
                    Placement(
                        Item(
                            p.item.name,
                            *p.item.size,
                            p.item.weight,
                            stackable=p.item.stackable,
                            max_weight_on_top=p.item.max_weight_on_top,
                            group=rng.choice(names),
                        ),
                        p.position,
                        p.rotation,
                    )
                    for p in bin.fixed
                ],
            )
            for bin in bins
        ]
    return items, bins, goal, support, groups


@pytest.mark.parametrize("with_rules", [False, True])
@pytest.mark.parametrize("start", range(5))
def test_it_agrees_with_brute_force(start, with_rules):
    found = Counter()
    for seed in range(start * 40, start * 40 + 40):
        items, bins, goal, support, groups = make_case(seed, with_rules)
        try:
            result = pack(items, bins, goal=goal, min_support=float(support), **groups)
        except ValueError as error:  # only when the rules are impossible together
            assert re.match(r"pack\(\): the group '.' (is fixed|cannot be)", str(error))
            continue
        costs = solve(items, bins, goal, support, **groups)
        best = max(costs), costs[max(costs)]
        got = result.placed_volume, result.cost
        assert got[0] <= best[0], seed
        assert result.volume_bound >= best[0], seed
        assert result.cost_bound <= min(c for v, c in costs.items() if v >= got[0])
        if result.is_optimal:
            assert got == best, seed
        found["cases"] += 1
        found["best"] += got == best
        found["proved"] += result.is_optimal
    assert found["cases"] > 20
    assert found["best"] >= found["cases"] - 1
    assert found["proved"] >= found["cases"] * 0.8


def test_one_bin_with_the_group_that_fills_it_more():
    items = [half("a", "x"), *[half("b", "y")] * 2]
    result = pack(items, [A, B], goal=Goal.FILL_BIN, apart=[("x", "y")])
    assert where(result) == [("b", "A"), ("b", "A")]
    assert result.is_optimal
