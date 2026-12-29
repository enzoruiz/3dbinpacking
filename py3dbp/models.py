"""What the caller describes: the items, the bins and what to look for."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from typing import Any

from ._numbers import Number, multiply, not_negative, positive, to_decimal

Size = tuple[Decimal, Decimal, Decimal]
Position = tuple[Decimal, Decimal, Decimal]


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


@dataclass(frozen=True, init=False)
class Item:
    """One item to pack. It never changes, so the same one can be used many times.

    With stackable=False nothing can be above it, not even with a gap.
    max_weight_on_top limits the weight it holds, counting the whole stack.
    """

    name: str
    width: Decimal
    height: Decimal
    depth: Decimal
    weight: Decimal
    rotations: tuple[Rotation, ...]
    stackable: bool
    max_weight_on_top: Decimal | None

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
    ) -> None:
        allowed = (rotations,) if isinstance(rotations, Rotation) else tuple(rotations)
        if not allowed or not all(isinstance(r, Rotation) for r in allowed):
            raise ValueError(
                f"{name}: rotations needs one or more Rotation values, got {allowed}"
            )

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
        numbers = tuple(to_decimal(item.name, "position", value) for value in position)
        if len(numbers) != 3:
            raise ValueError(
                f"{item.name}: position needs three numbers, got {len(numbers)}"
            )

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


@dataclass(frozen=True)
class Space:
    """An empty part of a bin."""

    position: Position
    size: Size

    @property
    def volume(self) -> Decimal:
        return multiply(*self.size)


@dataclass(frozen=True, init=False)
class Bin:
    """One bin. To have several equal ones, repeat it: [Bin("box", 9, 9, 9)] * 5.

    fixed is what is already in it: pack() puts the other items around.
    """

    name: str
    width: Decimal
    height: Decimal
    depth: Decimal
    max_weight: Decimal | None
    cost: Decimal = field(default=Decimal(1))
    fixed: tuple[Placement, ...] = field(default=())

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
    ) -> None:
        fixed = tuple(fixed)
        for placement in fixed:
            if not isinstance(placement, Placement):
                raise TypeError(
                    f"{name}: fixed needs Placement objects, got {placement!r}"
                )

        values = {
            "name": name,
            "width": positive(name, "width", width),
            "height": positive(name, "height", height),
            "depth": positive(name, "depth", depth),
            "max_weight": None
            if max_weight is None
            else not_negative(name, "max_weight", max_weight),
            "cost": not_negative(name, "cost", cost),
            "fixed": fixed,
        }
        for key, value in values.items():
            object.__setattr__(self, key, value)

        if fixed:
            from .checker import find_fixed_problems

            if problems := find_fixed_problems(self):
                raise ValueError(f"{name}: {'; '.join(problems)}")

    @property
    def size(self) -> Size:
        return self.width, self.height, self.depth

    @property
    def volume(self) -> Decimal:
        return multiply(*self.size)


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
    }
