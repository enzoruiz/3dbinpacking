"""What pack() gives back: where each item is, and how good the result is."""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from math import lcm
from typing import TYPE_CHECKING, Any

from ._numbers import add, from_fraction, get_priority_order
from ._spaces import Space as Region
from ._spaces import cut
from .models import (
    Bin,
    Goal,
    Item,
    Placement,
    Size,
    Space,
    describe_item,
    to_floats,
)
from .reasons import Reason, find_reasons

if TYPE_CHECKING:
    from matplotlib.figure import Figure


@dataclass(frozen=True)
class PackedBin:
    """A used bin and the items that pack() put in it.

    The ones that were already there are in bin.fixed. They count for the volume, the
    weight and the empty spaces.
    """

    bin: Bin
    placements: tuple[Placement, ...]

    @property
    def _everything(self) -> tuple[Placement, ...]:
        return *self.bin.fixed, *self.placements

    @property
    def used_volume(self) -> Decimal:
        return add(*(placement.item.volume for placement in self._everything))

    @property
    def volume_usage(self) -> float:
        """The used part of the bin, from 0.0 (empty) to 1.0 (full)."""
        return float(Fraction(self.used_volume) / Fraction(self.bin.volume))

    @property
    def used_size(self) -> Size:
        """The width, height and depth of the smallest box with all the items inside."""

        def measure(axis: int) -> Decimal:
            starts = [p.position[axis] for p in self._everything]
            ends = [add(p.position[axis], p.size[axis]) for p in self._everything]
            zero = Decimal(0)
            return add(max(ends, default=zero), min(starts, default=zero).copy_negate())

        return measure(0), measure(1), measure(2)

    @property
    def total_weight(self) -> Decimal:
        return add(*(placement.item.weight for placement in self._everything))

    @property
    def center_of_gravity(self) -> tuple[float, float, float] | None:
        """The mean of the centers of the items, by their weight.

        Each item has its weight in its middle. It is None when nothing has weight.
        """
        total = Fraction(self.total_weight)
        if not total:
            return None

        def find_center(axis: int) -> float:
            moment = Fraction(0)
            for p in self._everything:
                center = Fraction(p.position[axis]) + Fraction(p.size[axis]) / 2
                moment += center * Fraction(p.item.weight)
            return float(moment / total)

        return find_center(0), find_center(1), find_center(2)

    @property
    def axle_loads(self) -> tuple[float, ...]:
        """What each axle holds when the bin leaves, with its empty_load."""
        return tuple(float(load) for load in self._find_axle_loads())

    def _find_axle_loads(self) -> list[Fraction]:
        loads = []
        for axle, other in zip(self.bin.axles, self.bin.axles[::-1], strict=True):
            load = Fraction(axle.empty_load)
            far = Fraction(other.position)
            for p in self._everything:
                center = Fraction(p.position[2]) + Fraction(p.size[2]) / 2
                part = (far - center) / (far - Fraction(axle.position))
                load += part * Fraction(p.item.weight)
            loads.append(load)
        return loads

    def empty_spaces(self) -> tuple[Space, ...]:
        """Return the largest empty spaces, the biggest first.

        They overlap: a box fits somewhere if it fits inside one of them. That is for
        items without a gap: these spaces do not leave out the gaps.
        """
        return self._find_empty_spaces()

    def _find_empty_spaces(
        self, closed: Iterable[Space] = (), gap: Decimal | None = None
    ) -> tuple[Space, ...]:
        """Return the same without some more zones. It is only for the library.

        With a gap, they are the places for an item that has it: all the gaps are out.
        """
        zero = Decimal(0)

        def find_corners(thing: Placement | Space, gap: Decimal) -> tuple[Decimal, ...]:
            margins = gap, zero, gap
            low = (
                add(start, margin.copy_negate())
                for start, margin in zip(thing.position, margins, strict=True)
            )
            high = map(add, thing.position, thing.size, margins)
            return *low, *high

        margin = gap or zero
        width, height, depth = self.bin.size
        inside = add(width, margin.copy_negate()), add(depth, margin.copy_negate())
        if min(inside) <= margin:
            return ()
        corners: list[tuple[Decimal, ...]] = [
            (margin, zero, margin, inside[0], height, inside[1])
        ]
        for placement in self._everything:
            wanted = zero if gap is None else max(gap, placement.item.gap)
            corners.append(find_corners(placement, wanted))
        corners += [find_corners(zone, margin) for zone in self.bin.blocked]
        corners += [find_corners(zone, zero) for zone in closed]
        for shelf in self.bin.shelves:
            top = add(shelf.height, shelf.thickness)
            corners.append(
                (zero, shelf.height, zero, self.bin.width, top, self.bin.depth)
            )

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
        center = self.center_of_gravity
        return {
            **_describe_bin(self.bin),
            "used_volume": float(self.used_volume),
            "volume_usage": self.volume_usage,
            "used_size": to_floats(self.used_size),
            "total_weight": float(self.total_weight),
            "center_of_gravity": None if center is None else list(center),
            "axle_loads": list(self.axle_loads),
            "fixed": [placement.to_dict() for placement in self.bin.fixed],
            "shelves": [shelf.to_dict() for shelf in self.bin.shelves],
            "blocked": [zone.to_dict() for zone in self.bin.blocked],
            "placements": [placement.to_dict() for placement in self.placements],
        }


@dataclass(frozen=True)
class PackingResult:
    """The whole answer, with what is needed to check it.

    volume_bound: no packing places more volume, whatever the priority of the items.
    cost_bound: no packing that places this volume of each priority costs less. If all
    the items have the same priority, none that places more costs less either.
    priority_bounds: one number for each priority of the items, the most important one
    first. No packing places more volume of it, when it places as much as this one of
    all that matters more.
    """

    items: tuple[Item, ...]
    given_bins: tuple[Bin, ...]
    bins: tuple[PackedBin, ...]  # only the used ones
    unplaced: tuple[Item, ...]
    goal: Goal
    min_support: Decimal
    cost_bound: Decimal
    volume_bound: Decimal
    apart: tuple[tuple[str, str], ...] = ()
    together: tuple[str, ...] = ()
    priority_bounds: tuple[Decimal, ...] = ()

    @property
    def bins_used(self) -> int:
        return len(self.bins)

    @property
    def cost(self) -> Decimal:
        return add(*(packed.bin.cost for packed in self.bins))

    @property
    def placed_volume(self) -> Decimal:
        """The volume of the items that have a place, without the fixed ones."""
        placed = (p.item.volume for packed in self.bins for p in packed.placements)
        return add(*placed)

    @property
    def is_complete(self) -> bool:
        """Tell if every item has a place."""
        return not self.unplaced

    @property
    def is_optimal(self) -> bool:
        """Tell if it is proved that no packing is better, in volume and in cost.

        If the items have different priorities, the volume of each one counts in order.
        """
        if self.cost != self.cost_bound:
            return False
        placed = self._placed_by_priority
        if len(placed) < 2:
            return self.placed_volume == self.volume_bound
        return placed == self.priority_bounds

    @property
    def _placed_by_priority(self) -> tuple[Decimal, ...]:
        """The placed volume of each priority, the most important one first."""
        volumes = {item.priority: Decimal(0) for item in self.items}
        for packed in self.bins:
            for p in packed.placements:
                volumes[p.item.priority] = add(
                    volumes.get(p.item.priority, Decimal(0)), p.item.volume
                )
        order = sorted(volumes, key=get_priority_order)
        return tuple(volumes[value] for value in order)

    @property
    def unplaced_reasons(self) -> dict[Item, Reason]:
        """Tell why each item of unplaced has no place. Equal items are one."""
        return find_reasons(self)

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
        reasons = self.unplaced_reasons
        return {
            "goal": self.goal.value,
            "min_support": float(self.min_support),
            "apart": [list(pair) for pair in self.apart],
            "together": list(self.together),
            "is_complete": self.is_complete,
            "is_optimal": self.is_optimal,
            "bins_used": self.bins_used,
            "cost": float(self.cost),
            "cost_bound": float(self.cost_bound),
            "placed_volume": float(self.placed_volume),
            "volume_bound": float(self.volume_bound),
            "priority_bounds": [float(bound) for bound in self.priority_bounds],
            "bins": [packed.to_dict() for packed in self.bins],
            "unplaced": [
                {**describe_item(item), "reason": reasons[item].name}
                for item in self.unplaced
            ],
        }


@dataclass(frozen=True)
class BinChoice:
    """The answer of choose_bins(): the sizes to have, and each order in them."""

    orders: tuple[tuple[Item, ...], ...]
    candidates: tuple[Bin, ...]
    sizes: int  # the most that were asked for
    bins: tuple[Bin, ...]  # the chosen ones, in the order of the candidates
    results: tuple[PackingResult, ...]  # one for each order
    is_optimal: bool  # if it is proved that no other choice is better

    @property
    def _complete(self) -> list[PackingResult]:
        return [result for result in self.results if result.is_complete]

    @property
    def cost(self) -> Decimal:
        """The cost of the complete orders."""
        return add(*(result.cost for result in self._complete))

    @property
    def uses(self) -> dict[Bin, int]:
        """Tell how many of each size the complete orders need."""
        used = Counter(packed.bin for r in self._complete for packed in r.bins)
        return {bin: used[bin] for bin in self.bins}

    @property
    def incomplete(self) -> tuple[int, ...]:
        """The positions of the orders that have items without a place."""
        return tuple(n for n, r in enumerate(self.results) if not r.is_complete)

    def check(self) -> list[str]:
        """Check everything again, apart from the search. No problems, empty list."""
        from .checker import find_choice_problems

        return find_choice_problems(self)

    @property
    def is_valid(self) -> bool:
        return not self.check()

    def to_dict(self) -> dict[str, Any]:
        """Describe the choice with values that json accepts."""
        uses = self.uses
        return {
            "sizes": self.sizes,
            "is_optimal": self.is_optimal,
            "cost": float(self.cost),
            "incomplete": list(self.incomplete),
            "bins": [{**_describe_bin(bin), "uses": uses[bin]} for bin in self.bins],
            "results": [result.to_dict() for result in self.results],
        }


def _describe_bin(bin: Bin) -> dict[str, Any]:
    limit = bin.max_weight
    return {
        "name": bin.name,
        "width": float(bin.width),
        "height": float(bin.height),
        "depth": float(bin.depth),
        "max_weight": None if limit is None else float(limit),
        "cost": float(bin.cost),
        "door": None if bin.door is None else bin.door.value,
        "balance": None if bin.balance is None else bin.balance.to_dict(),
        "axles": [axle.to_dict() for axle in bin.axles],
    }
