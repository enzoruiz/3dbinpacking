"""Why an item has no place."""

from collections import Counter
from collections.abc import Iterator
from dataclasses import replace
from decimal import Decimal
from enum import Enum
from fractions import Fraction
from typing import TYPE_CHECKING

from ._numbers import add
from .models import Bin, Door, Goal, Item, Placement, Space, find_on_shelf

if TYPE_CHECKING:
    from .result import PackedBin, PackingResult


class Reason(Enum):
    """Why an item is unplaced. The first one that is true is used.

    With NO_ROOM, GROUP and BALANCE, another packing could have a place for it. The
    others are certain.
    """

    NO_BINS = "there are no bins"
    NOT_ALLOWED = "none of its bins was given"
    DOES_NOT_FIT = "it does not fit in any bin, even alone"
    TOO_HEAVY = "it is too heavy for every place where it fits"
    GROUP = "no room was found for its whole group"
    BALANCE = "there is room for it, but its weight would be in a bad place"
    NO_ROOM = "no room was found for it"


MOST_TRIES = 50  # places to look at, to know if BALANCE is the reason


# An empty space of a bin and the weight that can go in it.
_Room = tuple[Space, Fraction | None]


def find_reasons(result: "PackingResult") -> dict[Item, Reason]:
    """Return the reason of each different item that is unplaced."""
    if not result.unplaced:
        return {}

    bins = tuple(dict.fromkeys(result.given_bins))
    rooms: dict[Decimal, dict[Bin, list[_Room]]] = {}  # for each gap
    reasons = {}
    for item in dict.fromkeys(result.unplaced):
        if item.gap not in rooms:
            rooms[item.gap] = {bin: _get_rooms(bin, item.gap) for bin in bins}
        reason = _find_certain_reason(item, rooms[item.gap])
        if reason is None:
            if item.group in result.together:
                reason = Reason.GROUP
            elif _is_out_for_balance(result, item):
                reason = Reason.BALANCE
            else:
                reason = Reason.NO_ROOM
        reasons[item] = reason
    return reasons


def _find_certain_reason(item: Item, rooms: dict[Bin, list[_Room]]) -> Reason | None:
    if not rooms:
        return Reason.NO_BINS

    names = item.only_in
    allowed = [bin for bin in rooms if names is None or bin.name in names]
    if not allowed:
        return Reason.NOT_ALLOWED

    sizes = {rotation.apply(item.size) for rotation in item.rotations}
    limits = [
        limit
        for bin in allowed
        for space, limit in rooms[bin]
        if any(
            all(a <= b for a, b in zip(size, space.size, strict=True)) for size in sizes
        )
    ]
    if not limits:
        return Reason.DOES_NOT_FIT
    if all(limit is not None and item.weight > limit for limit in limits):
        return Reason.TOO_HEAVY
    return None


def _is_out_for_balance(result: "PackingResult", item: Item) -> bool:
    """Tell if an item could go in some bin as it is, but not with its limits."""
    from .checker import find_balance_problems, find_problems
    from .result import PackedBin

    tries = MOST_TRIES
    bins = list(result.bins)
    if not (bins and result.goal is Goal.FILL_BIN):
        used = Counter(packed.bin for packed in bins)
        free = Counter(result.given_bins) - used
        bins += [PackedBin(bin, ()) for bin in free]
    rotations = {rotation.apply(item.size): rotation for rotation in item.rotations}
    for packed in bins:
        if packed.bin.balance is None and not packed.bin.axles:
            continue
        for space in packed._find_empty_spaces(gap=item.gap):
            for size, rotation in rotations.items():
                if any(a > b for a, b in zip(size, space.size, strict=True)):
                    continue
                if not tries:
                    return False
                tries -= 1
                placement = Placement(item, space.position, rotation)
                full = _add(packed, placement)
                alone = replace(
                    result, items=(), given_bins=(full.bin,), bins=(full,), unplaced=()
                )
                bad = set(find_balance_problems(full.bin, full.placements))
                name = f"bin 1 ({full.bin.name}): "
                found = {
                    problem.removeprefix(name)
                    for problem in find_problems(alone)
                    if problem.startswith(name)
                }
                if bad and found == bad:
                    return True
    return False


def _add(packed: "PackedBin", placement: Placement) -> "PackedBin":
    """Return the bin with one more item, after the ones that go out later."""
    from .result import PackedBin

    stop = placement.item.stop
    later = [
        p
        for p in packed.placements
        if stop is None or p.item.stop is None or p.item.stop >= stop
    ]
    rest = packed.placements[len(later) :]
    return PackedBin(packed.bin, (*later, placement, *rest))


def _get_rooms(bin: Bin, gap: Decimal) -> list[_Room]:
    """Return the places in a bin for an item with a gap, before anything new goes in.

    With a door, only the ones that have a way to it.
    """
    from .result import PackedBin

    rooms = []
    for space in PackedBin(bin, ())._find_empty_spaces(_find_closed(bin), gap):
        limits = []
        if bin.max_weight is not None:
            fixed = (Fraction(p.item.weight) for p in bin.fixed)
            limits.append(Fraction(bin.max_weight) - sum(fixed))
        if bin.axles:  # both together
            most = sum(Fraction(a.max_load) - Fraction(a.empty_load) for a in bin.axles)
            fixed = (Fraction(p.item.weight) for p in bin.fixed)
            limits.append(Fraction(most - sum(fixed)))

        # A space never crosses a shelf, so only the nearest one below holds it.
        floor = Fraction(space.position[1])
        below = [s for s in bin.shelves if s.height < floor]
        shelf = max(below, key=lambda shelf: shelf.height, default=None)
        if shelf is not None and shelf.max_weight is not None:
            on_it = (
                Fraction(p.item.weight) for p in find_on_shelf(bin, shelf, bin.fixed)
            )
            limits.append(Fraction(shelf.max_weight) - sum(on_it))
        rooms.append((space, min(limits, default=None)))
    return rooms


def _find_closed(bin: Bin) -> Iterator[Space]:
    """Return the room behind each fixed item, as it is seen from the door.

    It has to agree with get_shadow(), which does it in the units of the search.
    """
    if bin.door is None:
        return
    for placement in bin.fixed:
        x, y, z = placement.position
        width, height, depth = placement.size
        if bin.door is Door.FRONT:
            position, size = (x, y, Decimal(0)), (width, height, z)
        elif bin.door is Door.RIGHT:
            position, size = (Decimal(0), y, z), (x, height, depth)
        else:
            end = add(x, width)
            room = add(bin.width, end.copy_negate())
            position, size = (end, y, z), (room, height, depth)
        if min(size) > 0:
            yield Space(position, size)
