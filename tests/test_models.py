"""Items and bins: validation, exact numbers, rotations and immutability."""

from dataclasses import FrozenInstanceError
from decimal import Decimal, localcontext

import pytest

from py3dbp import ALL_ROTATIONS, UPRIGHT_ROTATIONS, Bin, Item, Placement, Rotation


@pytest.mark.parametrize("make", [Item, Bin])
@pytest.mark.parametrize("field", ["width", "height", "depth"])
@pytest.mark.parametrize("value", [0, -1, "-0.1", 0.0])
def test_sizes_must_be_greater_than_zero(make, field, value):
    sizes = {"width": 1, "height": 1, "depth": 1, field: value}
    with pytest.raises(ValueError, match=f"box: {field} must be greater than 0"):
        make("box", **sizes)


@pytest.mark.parametrize(
    ("make", "field"),
    [
        (Item, "weight"),
        (Item, "max_weight_on_top"),
        (Bin, "max_weight"),
        (Bin, "cost"),
    ],
)
def test_weights_and_costs_can_be_zero_but_not_negative(make, field):
    assert getattr(make("box", 1, 1, 1, **{field: 0}), field) == 0
    with pytest.raises(ValueError, match=f"box: {field} cannot be negative, got -1"):
        make("box", 1, 1, 1, **{field: -1})


@pytest.mark.parametrize("make", [Item, Bin])
@pytest.mark.parametrize(
    ("value", "error", "message"),
    [
        (None, TypeError, "must be a number"),
        (True, TypeError, "must be a number"),
        ("wide", ValueError, "must be a number"),
        (float("nan"), ValueError, "must be finite"),
        (float("inf"), ValueError, "must be finite"),
        ("1e101", ValueError, "is out of range"),
        ("1e-101", ValueError, "is out of range"),
    ],
)
def test_sizes_must_be_normal_numbers(make, value, error, message):
    with pytest.raises(error, match=f"box: width {message}"):
        make("box", value, 1, 1)


@pytest.mark.parametrize("value", [0.1, "0.1", Decimal("0.1")])
def test_numbers_are_kept_as_written(value):
    item = Item("item", value, value, value, value, max_weight_on_top=value)
    bin = Bin("bin", value, value, value, value, cost=value)

    tenth = Decimal("0.1")
    assert item.size == bin.size == (tenth, tenth, tenth)
    assert item.weight == item.max_weight_on_top == bin.max_weight == bin.cost == tenth
    assert item.volume == bin.volume == Decimal("0.001")


def test_the_volume_does_not_depend_on_the_decimal_context():
    with localcontext(prec=3):
        assert Item("item", "1.0001", "1.0001", 1).volume == Decimal("1.00020001")


def test_defaults():
    item = Item("item", 1, 2, 3)
    assert (item.weight, item.stackable, item.max_weight_on_top) == (0, True, None)
    assert item.rotations == ALL_ROTATIONS

    bin = Bin("bin", 1, 2, 3)
    assert (bin.max_weight, bin.cost) == (None, 1)


def test_each_rotation_puts_the_named_sides_along_the_axes():
    sides = {"W": Decimal(1), "H": Decimal(2), "D": Decimal(3)}
    size = tuple(sides.values())

    assert len(ALL_ROTATIONS) == 6
    for rotation in ALL_ROTATIONS:
        assert rotation.apply(size) == tuple(sides[letter] for letter in rotation.name)


def test_upright_rotations_are_the_ones_that_keep_the_height():
    size = (Decimal(1), Decimal(2), Decimal(3))
    upright = {rotation for rotation in Rotation if rotation.apply(size)[1] == 2}
    assert set(UPRIGHT_ROTATIONS) == upright


def test_rotations_have_a_fixed_order_and_no_repeats():
    given = [Rotation.WDH, Rotation.WHD, Rotation.WDH]
    item = Item("item", 1, 2, 3, rotations=iter(given))
    assert item.rotations == (Rotation.WHD, Rotation.WDH)


@pytest.mark.parametrize("rotations", [[], [0], ["WHD"], [Rotation.WHD, None]])
def test_rotations_must_be_rotation_values(rotations):
    with pytest.raises(ValueError, match="item: rotations needs one or more"):
        Item("item", 1, 2, 3, rotations=rotations)


@pytest.mark.parametrize("thing", [Item("a", 1, 2, 3), Bin("a", 1, 2, 3)])
def test_items_and_bins_cannot_change(thing):
    with pytest.raises(FrozenInstanceError):
        thing.width = Decimal(9)
    assert thing.width == 1


def test_equal_values_are_the_same_item_or_bin():
    assert Item("a", 1, "2.0", 3) == Item("a", 1.0, 2, Decimal(3))
    assert len({Item("a", 1, "2.0", 3), Item("a", 1.0, 2, 3)}) == 1
    assert len({Bin("a", 1, "2.0", 3), Bin("a", 1.0, 2, 3)}) == 1

    assert Item("a", 1, 2, 3) != Item("b", 1, 2, 3)
    assert Item("a", 1, 2, 3) != Item("a", 1, 2, 3, stackable=False)
    assert Bin("a", 1, 2, 3) != Bin("a", 1, 2, 3, cost=2)


def test_one_rotation_does_not_need_a_list():
    item = Item("a", 1, 2, 3, rotations=Rotation.HWD)
    assert item.rotations == (Rotation.HWD,)


# Fixed items: the ones that are already in the bin.


def test_a_placement_accepts_any_number_and_does_not_turn_by_default():
    item = Item("a", 1, 2, 3)
    placement = Placement(item, [0.1, "2", 3])
    assert placement == Placement(item, (Decimal("0.1"), 2.0, 3), Rotation.WHD)
    assert placement.position == (Decimal("0.1"), 2, 3)
    assert all(type(value) is Decimal for value in placement.position)


@pytest.mark.parametrize("position", [(0, 0), (0, 0, 0, 0)])
def test_a_position_has_three_numbers(position):
    with pytest.raises(ValueError, match="a: position needs three numbers"):
        Placement(Item("a", 1, 2, 3), position)


@pytest.mark.parametrize("value", ["left", float("nan")])
def test_a_position_has_only_normal_numbers(value):
    with pytest.raises(ValueError, match="a: position must be"):
        Placement(Item("a", 1, 2, 3), (0, value, 0))


def test_a_bin_keeps_its_fixed_items_and_never_changes():
    fixed = Placement(Item("fridge", 1, 2, 1), (0, 0, 0))
    bin = Bin("truck", 4, 4, 4, fixed=iter([fixed]))

    assert bin.fixed == (fixed,)
    assert Bin("truck", 4, 4, 4).fixed == ()
    assert len({bin, Bin("truck", 4, 4, 4, fixed=[fixed]), Bin("truck", 4, 4, 4)}) == 2
    with pytest.raises(FrozenInstanceError):
        bin.fixed = ()


def test_fixed_needs_placements():
    with pytest.raises(TypeError, match="truck: fixed needs Placement objects"):
        Bin("truck", 4, 4, 4, fixed=[Item("fridge", 1, 2, 1)])


CUBE = Item("cube", 2, 2, 2, 5)


@pytest.mark.parametrize(
    ("fixed", "message"),
    [
        ([(CUBE, (3, 0, 0))], "cube at (3, 0, 0) is out of the bin in width"),
        ([(CUBE, (0, -1, 0))], "cube at (0, -1, 0) is out of the bin in height"),
        (
            [(CUBE, (0, 0, 0)), (Item("other", 1, 1, 1), (1, 1, 1))],
            "cube at (0, 0, 0) overlaps other at (1, 1, 1)",
        ),
        (
            [(Item("tall", 1, 2, 1, rotations=Rotation.WHD), (0, 0, 0), Rotation.HWD)],
            "tall at (0, 0, 0) has a rotation that is not allowed: HWD",
        ),
        (
            [(Item("vase", 1, 1, 1, stackable=False), (0, 0, 0)), (CUBE, (0, 2, 0))],
            "cube at (0, 2, 0) is above vase at (0, 0, 0), which is not stackable",
        ),
        (
            [
                (Item("weak", 1, 1, 1, max_weight_on_top=4), (0, 0, 0)),
                (CUBE, (0, 1, 0)),
            ],
            "weak at (0, 0, 0) holds more weight than its limit of 4",
        ),
        (
            [(CUBE, (0, 0, 0)), (CUBE, (2, 0, 0))],
            "the fixed items weigh more than the limit of 9",
        ),
    ],
)
def test_fixed_items_must_follow_the_rules(fixed, message):
    placements = [Placement(*values) for values in fixed]
    with pytest.raises(ValueError) as error:
        Bin("truck", 4, 4, 4, 9, fixed=placements)
    assert str(error.value) == f"truck: {message}"


def test_a_fixed_item_can_float_and_touch_the_limits():
    bin = Bin("truck", 4, 4, 4, 5, fixed=[Placement(CUBE, (2, 2, 2))])
    assert bin.fixed[0].item is CUBE
