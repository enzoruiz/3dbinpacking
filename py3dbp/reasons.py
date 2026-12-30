"""Why an item has no place."""

from collections.abc import Iterator
from decimal import Decimal
from enum import Enum
from fractions import Fraction
from typing import TYPE_CHECKING

from ._numbers import add
from .models import Bin, Door, Item, Space, find_on_shelf

if TYPE_CHECKING:
    from .result import PackingResult


class Reason(Enum):
    """Why an item is unplaced. The first one that is true is used.

    With NO_ROOM and GROUP, another packing could have a place for it. The others are
    certain.
    """

    NO_BINS = "there are no bins"
    NOT_ALLOWED = "none of its bins was given"
    DOES_NOT_FIT = "it does not fit in any bin, even alone"
    TOO_HEAVY = "it is too heavy for every place where it fits"
    GROUP = "no room was found for its whole group"
    NO_ROOM = "no room was found for it"


# An empty space of a bin and the weight that can go in it.
_Room = tuple[Space, Fraction | None]


def find_reasons(result: "PackingResult") -> dict[Item, Reason]:
    """Return the reason of each different item that is unplaced."""
    if not result.unplaced:
        return {}

    rooms = {bin: _get_rooms(bin) for bin in dict.fromkeys(result.given_bins)}
    reasons = {}
    for item in dict.fromkeys(result.unplaced):
        reason = _find_certain_reason(item, rooms)
        if reason is None:
            is_together = item.group in result.together
            reason = Reason.GROUP if is_together else Reason.NO_ROOM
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


def _get_rooms(bin: Bin) -> list[_Room]:
    """Return the empty spaces of a bin before anything new goes in.

    With a door, only the ones that have a way to it.
    """
    from .result import PackedBin

    rooms = []
    closed = (*bin.blocked, *_find_closed(bin))
    for space in PackedBin(bin, ())._find_empty_spaces(closed):
        limits = []
        if bin.max_weight is not None:
            fixed = (Fraction(p.item.weight) for p in bin.fixed)
            limits.append(Fraction(bin.max_weight) - sum(fixed))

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
