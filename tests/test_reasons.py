"""Why an item has no place."""

import json
import random

import pytest

from py3dbp import Bin, Item, Placement, Reason, Rotation, Shelf, Space, pack


def cube(name, side, weight=0, **options):
    return Item(name, side, side, side, weight, **options)


BOX = Bin("box", 10, 10, 10)
STICK = Item("stick", 12, 1, 1, rotations=Rotation.WHD)
SLAB = Item("slab", 10, 6, 10, 5, rotations=Rotation.WHD)


def get_reasons(items, bins, **options):
    result = pack(items, bins, **options)
    return {item.name: reason for item, reason in result.unplaced_reasons.items()}


@pytest.mark.parametrize(
    ("item", "bins", "reason"),
    [
        (cube("a", 1), [], Reason.NO_BINS),
        (cube("a", 11), [BOX], Reason.DOES_NOT_FIT),
        (STICK, [Bin("tall", 10, 12, 10)], Reason.DOES_NOT_FIT),
        (
            cube("a", 5, 9),
            [Bin("weak", 10, 10, 10, 8), Bin("small", 4, 4, 4, 20)],
            Reason.TOO_HEAVY,
        ),
        (cube("a", 11, 9), [Bin("weak", 10, 10, 10, 8)], Reason.DOES_NOT_FIT),
        (cube("a", 11, only_in="truck"), [BOX], Reason.NOT_ALLOWED),
        (cube("a", 11, only_in="truck"), [], Reason.NO_BINS),
        # It would fit in the other one.
        (
            cube("a", 5, only_in="tiny"),
            [BOX, Bin("tiny", 3, 3, 3)],
            Reason.DOES_NOT_FIT,
        ),
        # What the bin always has.
        (
            cube("a", 6),
            [Bin("box", 10, 10, 10, fixed=[Placement(cube("f", 2), (4, 4, 4))])],
            Reason.DOES_NOT_FIT,
        ),
        (
            cube("a", 6),
            [Bin("box", 10, 10, 10, blocked=[Space((4, 4, 4), (2, 2, 2))])],
            Reason.DOES_NOT_FIT,
        ),
        (
            cube("a", 6),
            [Bin("box", 10, 10, 10, shelves=[Shelf(4, 1)])],
            Reason.DOES_NOT_FIT,
        ),
        (SLAB, [Bin("box", 10, 10, 10, shelves=[Shelf(3, 1, 4)])], Reason.TOO_HEAVY),
        (
            cube("a", 5, 2),
            [Bin("box", 10, 10, 10, 6, fixed=[Placement(cube("f", 2, 5), (0, 0, 0))])],
            Reason.TOO_HEAVY,
        ),
    ],
)
def test_each_certain_reason(item, bins, reason):
    assert get_reasons([item], bins) == {item.name: reason}


@pytest.mark.parametrize(
    ("position", "reason"),
    [
        ((0, 9, 0), Reason.NO_ROOM),  # on the shelf above, so it does not count
        ((9, 4, 9), Reason.TOO_HEAVY),
    ],
)
def test_the_fixed_items_of_a_shelf_count_for_its_limit(position, reason):
    # Only the middle part has room for the slab, and it is held by the first shelf.
    slab = Item("slab", 8, 3, 8, 5, rotations=Rotation.WHD)
    fixed = [Placement(cube("f", 1, 2), position)]
    shelves = [Shelf(2, 1, 6), Shelf(7, 1)]
    box = Bin("box", 10, 10, 10, shelves=shelves, fixed=fixed)
    result = pack([slab, slab], [box])
    assert set(result.unplaced_reasons.values()) == {reason}


def test_no_room():
    items = [cube("a", 10), cube("b", 10), cube("b", 10)]
    result = pack(items, [BOX])
    assert set(result.unplaced_reasons.values()) == {Reason.NO_ROOM}
    assert list(result.unplaced_reasons) == list(dict.fromkeys(result.unplaced))


def test_a_group_that_is_left_out():
    kit = [SLAB, SLAB, cube("extra", 11)]
    items = [Item(i.name, *i.size, rotations=i.rotations, group="kit") for i in kit]
    assert get_reasons(items, [BOX], together=["kit"]) == {
        "slab": Reason.GROUP,
        "extra": Reason.DOES_NOT_FIT,
    }


def test_nothing_without_a_place():
    assert pack([cube("a", 1)], [BOX]).unplaced_reasons == {}


def test_the_texts():
    assert {reason.name: reason.value for reason in Reason} == {
        "NO_BINS": "there are no bins",
        "NOT_ALLOWED": "none of its bins was given",
        "DOES_NOT_FIT": "it does not fit in any bin, even alone",
        "TOO_HEAVY": "it is too heavy for every place where it fits",
        "GROUP": "no room was found for its whole group",
        "BALANCE": "there is room for it, but its weight would be in a bad place",
        "NO_ROOM": "no room was found for it",
    }


def test_the_plain_values_have_the_reason():
    plain = json.loads(json.dumps(pack([cube("a", 11)], [BOX]).to_dict()))
    assert [one["reason"] for one in plain["unplaced"]] == ["DOES_NOT_FIT"]


def test_a_certain_reason_does_not_depend_on_the_other_items():
    rng = random.Random(4)
    found = set()
    for _ in range(150):
        bins = [
            Bin(
                name,
                *(rng.randint(3, 6) for _ in range(3)),
                rng.choice((None, 3, 6)),
                shelves=rng.choice(([], [Shelf(2, 1, rng.choice((None, 2)))])),
            )
            for name in "ab"[: rng.randint(1, 2)]
        ]
        items = [
            Item(
                f"{n}",
                *(rng.randint(1, 6) for _ in range(3)),
                rng.randint(0, 6),
                rotations=rng.choice((tuple(Rotation), Rotation.WHD)),
                only_in=rng.choice((None, None, "a", "b")),
            )
            for n in range(6)
        ]
        result = pack(items, bins)
        for item, reason in result.unplaced_reasons.items():
            alone = pack([item], bins)
            assert bool(alone.unplaced) == (reason is not Reason.NO_ROOM)
            assert alone.is_complete or alone.unplaced_reasons == {item: reason}
            found.add(reason)
    assert len(found) == 4
