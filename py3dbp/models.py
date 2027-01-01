"""What the caller describes: the items, the bins and what to look for."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from operator import index
from typing import Any, TypeVar

from ._numbers import Number, multiply, not_negative, positive, to_decimal

Size = tuple[Decimal, Decimal, Decimal]
Position = tuple[Decimal, Decimal, Decimal]
_T = TypeVar("_T")


class Rotation(Enum):
    """Which side of the item goes along the width, the height and the depth."""

    WHD = (0, 1, 2)
    HWD = (1, 0, 2)
    HDW = (1, 2, 0)
    DHW = (2, 1, 0)
    DWH = (2, 0, 1)
    WDH = (0, 2, 1)

    def apply(self, size: Size) -> Size:
        first, second, third = self.value
        return size[first], size[second], size[third]


ALL_ROTATIONS = tuple(Rotation)
UPRIGHT_ROTATIONS = (Rotation.WHD, Rotation.DHW)  # the height stays vertical


class Goal(Enum):
    """What makes one result better than another.

    Both place as much volume as possible first. FEWEST_BINS then looks for the
    lowest total cost, which is the number of bins unless they have a cost. FILL_BIN
    uses only one of the bins.
    """

    FEWEST_BINS = "fewest_bins"
    FILL_BIN = "fill_bin"


class Door(Enum):
    """Which side of a bin is open to load it. It is the whole side."""

    FRONT = "front"  # at the depth of the bin, like the door of a truck
    LEFT = "left"  # at x = 0
    RIGHT = "right"  # at the width of the bin


@dataclass(frozen=True, init=False)
class Item:
    """One item to pack. It never changes, so the same one can be used many times.

    With stackable=False nothing can be above it, not even with a gap.
    max_weight_on_top limits the weight it holds, counting the whole stack.
    group is for the rules of pack() about items that go together or apart.
    only_in has the names of the only bins where it can go.
    stop says where it goes out: 1 is the first place where the truck stops.
    priority says what goes in first when not everything fits: 1 is what matters most,
    and the items without it go after all the others.
    only_on_top has the only groups that can be above it, also with a gap.
    max_stack is how many items with its name can be in a stack, one above another,
    counting this one. Others in between change nothing, and a shelf ends both rules.
    gap is the free room on its four sides, whatever its rotation is: to the walls, to
    the blocked zones and to the other items. Between two items the larger gap counts.
    There is none above or below.
    """

    name: str
    width: Decimal
    height: Decimal
    depth: Decimal
    weight: Decimal
    rotations: tuple[Rotation, ...]
    stackable: bool
    max_weight_on_top: Decimal | None
    group: str | None = field(default=None)
    only_in: tuple[str, ...] | None = field(default=None)
    stop: int | None = field(default=None)
    priority: int | None = field(default=None)
    only_on_top: tuple[str, ...] | None = field(default=None)
    max_stack: int | None = field(default=None)
    gap: Decimal = field(default=Decimal(0))

    def __init__(
        self,
        name: str,
        width: Number,
        height: Number,
        depth: Number,
        weight: Number = 0,
        *,
        rotations: Iterable[Rotation] | Rotation = ALL_ROTATIONS,
        stackable: bool = True,
        max_weight_on_top: Number | None = None,
        group: str | None = None,
        only_in: Iterable[str] | str | None = None,
        stop: int | None = None,
        priority: int | None = None,
        only_on_top: Iterable[str] | str | None = None,
        max_stack: int | None = None,
        gap: Number = 0,
    ) -> None:
        allowed = (rotations,) if isinstance(rotations, Rotation) else tuple(rotations)
        if not allowed or not all(isinstance(r, Rotation) for r in allowed):
            raise ValueError(
                f"{name}: rotations needs one or more Rotation values, got {allowed}"
            )

        if only_in is not None:
            only_in = read_texts(name, "only_in", only_in)
            if not only_in:
                raise ValueError(f"{name}: only_in needs one or more names")
        if only_on_top is not None:
            only_on_top = read_texts(name, "only_on_top", only_on_top)
            if not only_on_top:
                raise ValueError(
                    f"{name}: only_on_top needs one or more groups. "
                    "If nothing can be on top, use stackable=False"
                )
            if not stackable:
                raise ValueError(
                    f"{name}: use only_on_top or stackable=False, but not both"
                )
        if group is not None:
            (group,) = read_texts(name, "group", (group,))

        limit = max_weight_on_top
        values = {
            "name": name,
            "width": positive(name, "width", width),
            "height": positive(name, "height", height),
            "depth": positive(name, "depth", depth),
            "weight": not_negative(name, "weight", weight),
            "rotations": tuple(r for r in Rotation if r in allowed),
            "stackable": bool(stackable),
            "max_weight_on_top": None
            if limit is None
            else not_negative(name, "max_weight_on_top", limit),
            "group": group,
            "only_in": only_in,
            "stop": _read_position(name, "stop", stop),
            "priority": _read_position(name, "priority", priority),
            "only_on_top": only_on_top,
            "max_stack": _read_position(name, "max_stack", max_stack),
            "gap": not_negative(name, "gap", gap),
        }
        for key, value in values.items():
            object.__setattr__(self, key, value)

    @property
    def size(self) -> Size:
        return self.width, self.height, self.depth

    @property
    def volume(self) -> Decimal:
        return multiply(*self.size)


@dataclass(frozen=True, init=False)
class Placement:
    """One item in a bin. The position is its lowest corner; the height goes up."""

    item: Item
    position: Position
    rotation: Rotation

    def __init__(
        self,
        item: Item,
        position: Iterable[Number],
        rotation: Rotation = Rotation.WHD,
    ) -> None:
        numbers = _read_three(item.name, "position", position)
        object.__setattr__(self, "item", item)
        object.__setattr__(self, "position", numbers)
        object.__setattr__(self, "rotation", Rotation(rotation))

    @property
    def size(self) -> Size:
        """The room it takes along each axis, after the rotation."""
        return self.rotation.apply(self.item.size)

    def to_dict(self) -> dict[str, Any]:
        return {
            "item": describe_item(self.item),
            "position": to_floats(self.position),
            "rotation": self.rotation.name,
            "size": to_floats(self.size),
        }


@dataclass(frozen=True, init=False)
class Space:
    """A part of a bin. The position is its lowest corner."""

    position: Position
    size: Size

    def __init__(self, position: Iterable[Number], size: Iterable[Number]) -> None:
        object.__setattr__(self, "position", _read_three("space", "position", position))
        object.__setattr__(self, "size", _read_three("space", "size", size))
        for side in self.size:
            positive("space", "size", side)

    @property
    def volume(self) -> Decimal:
        return multiply(*self.size)

    def to_dict(self) -> dict[str, Any]:
        return {"position": to_floats(self.position), "size": to_floats(self.size)}


@dataclass(frozen=True, init=False)
class Shelf:
    """A shelf that covers the whole width and depth of a bin.

    height is from the floor of the bin to the lower side of the shelf. max_weight
    limits what is on it, until the next shelf.
    """

    height: Decimal
    thickness: Decimal
    max_weight: Decimal | None

    def __init__(
        self, height: Number, thickness: Number, max_weight: Number | None = None
    ) -> None:
        limit = max_weight
        if limit is not None:
            limit = not_negative("shelf", "max_weight", limit)
        object.__setattr__(self, "height", not_negative("shelf", "height", height))
        object.__setattr__(self, "thickness", positive("shelf", "thickness", thickness))
        object.__setattr__(self, "max_weight", limit)

    def to_dict(self) -> dict[str, Any]:
        limit = self.max_weight
        return {
            "height": float(self.height),
            "thickness": float(self.thickness),
            "max_weight": None if limit is None else float(limit),
        }


@dataclass(frozen=True, init=False)
class Balance:
    """Where the center of gravity of a bin can be, from side to side.

    Each limit is a pair of numbers from 0, one end of that side, to 1, the other end.
    None is no limit.
    """

    width: tuple[Decimal, Decimal] | None
    depth: tuple[Decimal, Decimal] | None

    def __init__(
        self,
        *,
        width: Iterable[Number] | None = None,
        depth: Iterable[Number] | None = None,
    ) -> None:
        if width is None and depth is None:
            raise ValueError("balance: it needs a limit for the width or the depth")
        object.__setattr__(self, "width", _read_range("width", width))
        object.__setattr__(self, "depth", _read_range("depth", depth))

    def to_dict(self) -> dict[str, Any]:
        return {
            "width": None if self.width is None else to_floats(self.width),
            "depth": None if self.depth is None else to_floats(self.depth),
        }


@dataclass(frozen=True, init=False)
class Axle:
    """One of the two places where a truck rests: an axle, or a group of them.

    position is along the depth of the bin, from the same corner as the items, and it
    can be out of the bin. max_load is the most that it holds, and empty_load is what it
    already holds without items.
    """

    position: Decimal
    max_load: Decimal
    empty_load: Decimal

    def __init__(
        self, position: Number, max_load: Number, *, empty_load: Number = 0
    ) -> None:
        values = {
            "position": to_decimal("axle", "position", position),
            "max_load": not_negative("axle", "max_load", max_load),
            "empty_load": not_negative("axle", "empty_load", empty_load),
        }
        if values["empty_load"] > values["max_load"]:
            raise ValueError(
                f"axle: empty_load is {values['empty_load']:f}, "
                f"over its max_load of {values['max_load']:f}"
            )
        for key, value in values.items():
            object.__setattr__(self, key, value)

    def to_dict(self) -> dict[str, float]:
        return {
            "position": float(self.position),
            "max_load": float(self.max_load),
            "empty_load": float(self.empty_load),
        }


@dataclass(frozen=True, init=False)
class Bin:
    """One bin. To have several equal ones, repeat it: [Bin("box", 9, 9, 9)] * 5.

    fixed is what is already in it: pack() puts the other items around. Nothing goes
    into the blocked spaces, and nothing can rest on them.

    With a door, there is an order to load the new items: the way of each one to the
    door is free, and the stops go from the last one to the first.

    balance says where the center of gravity has to be when the bin is full. The fixed
    items count.

    axles are the two places where a truck rests. Each one holds from 0 to its limit,
    also after each stop.
    """

    name: str
    width: Decimal
    height: Decimal
    depth: Decimal
    max_weight: Decimal | None
    cost: Decimal = field(default=Decimal(1))
    fixed: tuple[Placement, ...] = field(default=())
    shelves: tuple[Shelf, ...] = field(default=())
    blocked: tuple[Space, ...] = field(default=())
    door: Door | None = field(default=None)
    balance: Balance | None = field(default=None)
    axles: tuple[Axle, ...] = field(default=())

    def __init__(
        self,
        name: str,
        width: Number,
        height: Number,
        depth: Number,
        max_weight: Number | None = None,
        *,
        cost: Number = 1,
        fixed: Iterable[Placement] = (),
        shelves: Iterable[Shelf] = (),
        blocked: Iterable[Space] = (),
        door: Door | None = None,
        balance: Balance | None = None,
        axles: Iterable[Axle] = (),
    ) -> None:
        if door is not None and not isinstance(door, Door):
            raise TypeError(f"{name}: door must be a Door, got {door!r}")
        if balance is not None and not isinstance(balance, Balance):
            raise TypeError(f"{name}: balance must be a Balance, got {balance!r}")

        values = {
            "name": name,
            "width": positive(name, "width", width),
            "height": positive(name, "height", height),
            "depth": positive(name, "depth", depth),
            "max_weight": None
            if max_weight is None
            else not_negative(name, "max_weight", max_weight),
            "cost": not_negative(name, "cost", cost),
            "fixed": _read_all(name, "fixed", fixed, Placement),
            "shelves": _read_all(name, "shelves", shelves, Shelf),
            "blocked": _read_all(name, "blocked", blocked, Space),
            "door": door,
            "balance": balance,
            "axles": _read_axles(name, axles),
        }
        for key, value in values.items():
            object.__setattr__(self, key, value)

        for placement in self.fixed:
            if placement.item.stop is not None:
                raise ValueError(
                    f"{name}: {placement.item.name} is fixed, so it cannot have a stop"
                )
        if self.fixed or self.shelves or self.blocked:
            from .checker import find_empty_bin_problems

            if problems := find_empty_bin_problems(self):
                raise ValueError(f"{name}: {'; '.join(problems)}")

    @property
    def size(self) -> Size:
        return self.width, self.height, self.depth

    @property
    def volume(self) -> Decimal:
        return multiply(*self.size)


def read_texts(owner: str, field: str, texts: Iterable[str]) -> tuple[str, ...]:
    """Return the texts in a tuple. A single one is the same as a list of one."""
    texts = (texts,) if isinstance(texts, str) else tuple(texts)
    for text in texts:
        if not isinstance(text, str):
            raise TypeError(f"{owner}: {field} must be text, got {text!r}")
    return texts


def find_on_shelf(
    bin: Bin, shelf: Shelf, placements: Iterable[Placement]
) -> list[Placement]:
    """Return the ones that are over a shelf of the bin and under the next one."""
    higher = [other.height for other in bin.shelves if other.height > shelf.height]
    ceiling = min(higher, default=bin.height)
    return [p for p in placements if shelf.height < p.position[1] < ceiling]


def _read_position(owner: str, field: str, value: int | None) -> int | None:
    """Return a whole number from 1, or None if there is none."""
    if value is None:
        return None
    try:
        number = None if isinstance(value, bool) else index(value)
    except TypeError:
        number = None
    if number is None:
        raise TypeError(f"{owner}: {field} must be a whole number, got {value!r}")
    if number < 1:
        raise ValueError(f"{owner}: {field} must be 1 or more, got {value}")
    return number


def _read_axles(owner: str, axles: Iterable[Axle]) -> tuple[Axle, ...]:
    axles = _read_all(owner, "axles", axles, Axle)
    if len(axles) not in (0, 2):
        raise ValueError(
            f"{owner}: axles needs two of them, got {len(axles)}. A group of axles "
            "counts as one, at its middle"
        )
    if axles and axles[0].position == axles[1].position:
        raise ValueError(
            f"{owner}: the two axles are at {axles[0].position:f}. A group of axles "
            "counts as one, at its middle"
        )
    return axles


def _read_range(
    field: str, values: Iterable[Number] | None
) -> tuple[Decimal, Decimal] | None:
    if values is None:
        return None
    numbers = tuple(not_negative("balance", field, value) for value in values)
    if len(numbers) != 2:
        raise ValueError(f"balance: {field} needs two numbers, got {len(numbers)}")
    low, high = numbers
    if high > 1:
        raise ValueError(f"balance: {field} goes from 0 to 1, got {high:f}")
    if low > high:
        raise ValueError(
            f"balance: {field} goes from the lowest to the highest number, "
            f"got ({low:f}, {high:f})"
        )
    return low, high


def _read_three(owner: str, field: str, values: Iterable[Number]) -> Position:
    numbers = tuple(to_decimal(owner, field, value) for value in values)
    if len(numbers) != 3:
        raise ValueError(f"{owner}: {field} needs three numbers, got {len(numbers)}")
    return numbers


def _read_all(
    owner: str, field: str, things: Iterable[_T], kind: type[_T]
) -> tuple[_T, ...]:
    things = tuple(things)
    for thing in things:
        if not isinstance(thing, kind):
            raise TypeError(
                f"{owner}: {field} needs {kind.__name__} objects, got {thing!r}"
            )
    return things


def to_floats(values: tuple[Decimal, ...]) -> list[float]:
    return [float(value) for value in values]


def describe_item(item: Item) -> dict[str, Any]:
    limit = item.max_weight_on_top
    return {
        "name": item.name,
        "width": float(item.width),
        "height": float(item.height),
        "depth": float(item.depth),
        "weight": float(item.weight),
        "rotations": [rotation.name for rotation in item.rotations],
        "stackable": item.stackable,
        "max_weight_on_top": None if limit is None else float(limit),
        "group": item.group,
        "only_in": None if item.only_in is None else list(item.only_in),
        "stop": item.stop,
        "priority": item.priority,
        "only_on_top": None if item.only_on_top is None else list(item.only_on_top),
        "max_stack": item.max_stack,
        "gap": float(item.gap),
    }
