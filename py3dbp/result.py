"""What pack() gives back: where each item is, and how good the result is."""

from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from math import lcm
from typing import TYPE_CHECKING, Any

from ._numbers import add, from_fraction, multiply
from ._spaces import Space as Region
from ._spaces import cut
from .models import Bin, Goal, Item, Rotation, Size

if TYPE_CHECKING:
    from matplotlib.figure import Figure

Position = tuple[Decimal, Decimal, Decimal]


@dataclass(frozen=True)
class Placement:
    """One item in a bin. The position is its lowest corner; the height goes up."""

    item: Item
    position: Position
    rotation: Rotation

    @property
    def size(self) -> Size:
        """The room it takes along each axis, after the rotation."""
        return self.rotation.apply(self.item.size)

    def to_dict(self) -> dict[str, Any]:
        return {
            "item": _describe_item(self.item),
            "position": _to_floats(self.position),
            "rotation": self.rotation.name,
            "size": _to_floats(self.size),
        }


@dataclass(frozen=True)
class Space:
    """An empty part of a bin."""

    position: Position
    size: Size

    @property
    def volume(self) -> Decimal:
        return multiply(*self.size)


@dataclass(frozen=True)
class PackedBin:
    """A used bin and the items that are in it."""

    bin: Bin
    placements: tuple[Placement, ...]

    @property
    def used_volume(self) -> Decimal:
        return add(*(placement.item.volume for placement in self.placements))

    @property
    def volume_usage(self) -> float:
        """The used part of the bin, from 0.0 (empty) to 1.0 (full)."""
        return float(Fraction(self.used_volume) / Fraction(self.bin.volume))

    @property
    def total_weight(self) -> Decimal:
        return add(*(placement.item.weight for placement in self.placements))

    def empty_spaces(self) -> tuple[Space, ...]:
        """Return the largest empty spaces, the biggest first.

        They overlap: a box fits somewhere if it fits inside one of them.
        """
        zero = Decimal(0)
        corners: list[tuple[Decimal, ...]] = [(zero, zero, zero, *self.bin.size)]
        for placement in self.placements:
            opposite = map(add, placement.position, placement.size)
            corners.append((*placement.position, *opposite))

        # Whole numbers are exact, and much faster than fractions.
        ratios = [[side.as_integer_ratio() for side in corner] for corner in corners]
        unit = lcm(*(bottom for corner in ratios for _, bottom in corner))
        regions: list[Region] = []
        for corner in ratios:
            x1, y1, z1, x2, y2, z2 = (top * (unit // bottom) for top, bottom in corner)
            regions.append((x1, y1, z1, x2, y2, z2))

        spaces = regions[:1]  # the whole bin
        for region in regions[1:]:
            spaces = cut(spaces, region)

        found = []
        for x1, y1, z1, x2, y2, z2 in spaces:
            size = x2 - x1, y2 - y1, z2 - z1
            found.append((-size[0] * size[1] * size[2], (x1, y1, z1), size))

        def to_decimals(values: tuple[int, int, int]) -> Size:
            x, y, z = (from_fraction(Fraction(value, unit)) for value in values)
            return x, y, z

        return tuple(
            Space(to_decimals(position), to_decimals(size))
            for _, position, size in sorted(found)
        )

    def plot(self) -> "Figure":
        """Draw the bin and its items in 3D. Needs `pip install "py3dbp[plot]"`."""
        from .plotting import plot_bin

        return plot_bin(self)

    def to_html(self) -> str:
        """Return a web page with this bin in 3D. See PackingResult.to_html()."""
        from .webpage import make_bin_page

        return make_bin_page(self)

    def to_dict(self) -> dict[str, Any]:
        """Describe the bin and its items with values that json accepts."""
        limit = self.bin.max_weight
        return {
            "name": self.bin.name,
            "width": float(self.bin.width),
            "height": float(self.bin.height),
            "depth": float(self.bin.depth),
            "max_weight": None if limit is None else float(limit),
            "cost": float(self.bin.cost),
            "used_volume": float(self.used_volume),
            "volume_usage": self.volume_usage,
            "total_weight": float(self.total_weight),
            "placements": [placement.to_dict() for placement in self.placements],
        }


@dataclass(frozen=True)
class PackingResult:
    """The whole answer, with what is needed to check it.

    cost_bound: no packing that places at least this volume costs less.
    volume_bound: no packing places more volume.
    """

    items: tuple[Item, ...]
    given_bins: tuple[Bin, ...]
    bins: tuple[PackedBin, ...]  # only the used ones
    unplaced: tuple[Item, ...]
    goal: Goal
    min_support: Decimal
    cost_bound: Decimal
    volume_bound: Decimal

    @property
    def bins_used(self) -> int:
        return len(self.bins)

    @property
    def cost(self) -> Decimal:
        return add(*(packed.bin.cost for packed in self.bins))

    @property
    def placed_volume(self) -> Decimal:
        return add(*(packed.used_volume for packed in self.bins))

    @property
    def is_complete(self) -> bool:
        """Tell if every item has a place."""
        return not self.unplaced

    @property
    def is_optimal(self) -> bool:
        """Tell if it is proved that no packing is better, in volume and in cost."""
        return self.placed_volume == self.volume_bound and self.cost == self.cost_bound

    def check(self) -> list[str]:
        """Check everything again, apart from the search. No problems, empty list."""
        from .checker import find_problems

        return find_problems(self)

    @property
    def is_valid(self) -> bool:
        return not self.check()

    def to_html(self) -> str:
        """Return a web page to see all the bins in 3D and find each item.

        Write it to a file and open it in a browser. It has everything inside: it needs
        no internet and no other files.
        """
        from .webpage import make_result_page

        return make_result_page(self)

    def to_dict(self) -> dict[str, Any]:
        """Describe the result with values that json accepts."""
        return {
            "goal": self.goal.value,
            "min_support": float(self.min_support),
            "is_complete": self.is_complete,
            "is_optimal": self.is_optimal,
            "bins_used": self.bins_used,
            "cost": float(self.cost),
            "cost_bound": float(self.cost_bound),
            "placed_volume": float(self.placed_volume),
            "volume_bound": float(self.volume_bound),
            "bins": [packed.to_dict() for packed in self.bins],
            "unplaced": [_describe_item(item) for item in self.unplaced],
        }


def _to_floats(values: tuple[Decimal, ...]) -> list[float]:
    return [float(value) for value in values]


def _describe_item(item: Item) -> dict[str, Any]:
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
