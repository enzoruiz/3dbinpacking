from collections.abc import Iterable, Sequence
from copy import copy
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from typing import Any, Literal, get_args

from .auxiliary_methods import boxes_overlap, intersect, round_input, set_to_decimal
from .constants import Axis, RotationType

DEFAULT_NUMBER_OF_DECIMALS = 3
START_POSITION: list[Any] = [0, 0, 0]

# Sizes and weights hold the caller's value until format_numbers() turns them into
# Decimal, so those attributes are typed as Any.
Number = int | float | str | Decimal

Order = Literal["smaller_first", "bigger_first", "unchanged"]


class Item:
    allowed_rotations: Sequence[int] = RotationType.ALL

    def __init__(
        self,
        name: str,
        width: Number,
        height: Number,
        depth: Number,
        weight: Number,
        allowed_rotations: Iterable[int] = RotationType.ALL,
    ) -> None:
        rotations = list(allowed_rotations)
        if not rotations or any(r not in RotationType.ALL for r in rotations):
            raise ValueError(
                "allowed_rotations needs one or more RotationType values, "
                f"got {rotations}"
            )

        self.name = name
        self.width: Any = width
        self.height: Any = height
        self.depth: Any = depth
        self.weight: Any = weight
        self.allowed_rotations = rotations
        self.rotation_type = 0
        self.position: list[Any] = list(START_POSITION)
        self.number_of_decimals = DEFAULT_NUMBER_OF_DECIMALS

    def format_numbers(self, number_of_decimals: int) -> None:
        # Rounding up keeps an item from fitting where the real one would not.
        self.width = round_input(self.width, number_of_decimals, ROUND_CEILING)
        self.height = round_input(self.height, number_of_decimals, ROUND_CEILING)
        self.depth = round_input(self.depth, number_of_decimals, ROUND_CEILING)
        self.weight = round_input(self.weight, number_of_decimals, ROUND_CEILING)
        self.number_of_decimals = number_of_decimals

    def string(self) -> str:
        return "%s(%sx%sx%s, weight: %s) pos(%s) rt(%s) vol(%s)" % (
            self.name,
            self.width,
            self.height,
            self.depth,
            self.weight,
            self.position,
            self.rotation_type,
            self.get_volume(),
        )

    def get_volume(self) -> Decimal:
        return set_to_decimal(
            self.width * self.height * self.depth, self.number_of_decimals
        )

    def get_dimension(self) -> list[Any]:
        if self.rotation_type == RotationType.RT_WHD:
            dimension = [self.width, self.height, self.depth]
        elif self.rotation_type == RotationType.RT_HWD:
            dimension = [self.height, self.width, self.depth]
        elif self.rotation_type == RotationType.RT_HDW:
            dimension = [self.height, self.depth, self.width]
        elif self.rotation_type == RotationType.RT_DHW:
            dimension = [self.depth, self.height, self.width]
        elif self.rotation_type == RotationType.RT_DWH:
            dimension = [self.depth, self.width, self.height]
        elif self.rotation_type == RotationType.RT_WDH:
            dimension = [self.width, self.depth, self.height]
        else:
            dimension = []

        return dimension


class Bin:
    # The part of items placed by the last pack(). A packer that distributes items
    # shares this list, so it can tell later which ones were still in the bin.
    _packed_items: "list[Item]" = []

    def __init__(
        self,
        name: str,
        width: Number,
        height: Number,
        depth: Number,
        max_weight: Number,
    ) -> None:
        self.name = name
        self.width: Any = width
        self.height: Any = height
        self.depth: Any = depth
        self.max_weight: Any = max_weight
        self.items: list[Item] = []
        self.unfitted_items: list[Item] = []
        self.number_of_decimals = DEFAULT_NUMBER_OF_DECIMALS

    def format_numbers(self, number_of_decimals: int) -> None:
        self.width = round_input(self.width, number_of_decimals, ROUND_FLOOR)
        self.height = round_input(self.height, number_of_decimals, ROUND_FLOOR)
        self.depth = round_input(self.depth, number_of_decimals, ROUND_FLOOR)
        self.max_weight = round_input(self.max_weight, number_of_decimals, ROUND_FLOOR)
        self.number_of_decimals = number_of_decimals

    def string(self) -> str:
        return "%s(%sx%sx%s, max_weight:%s) vol(%s)" % (
            self.name,
            self.width,
            self.height,
            self.depth,
            self.max_weight,
            self.get_volume(),
        )

    def get_volume(self) -> Decimal:
        return set_to_decimal(
            self.width * self.height * self.depth, self.number_of_decimals
        )

    def get_total_weight(self) -> Decimal:
        total_weight = 0

        for item in self.items:
            total_weight += item.weight

        return set_to_decimal(total_weight, self.number_of_decimals)

    def put_item(self, item: Item, pivot: list[Any]) -> bool:
        # An item is one physical object, so it cannot be in the bin twice.
        if any(placed is item for placed in self.items):
            return False

        # One pass over the bin discards most positions before trying rotations.
        sizes = (item.width, item.height, item.depth)
        smallest = [min(sizes)] * 3
        largest = [max(sizes)] * 3
        obstacles = []

        for placed in self.items:
            dimension = placed.get_dimension()
            if boxes_overlap(placed.position, dimension, pivot, largest):
                if boxes_overlap(placed.position, dimension, pivot, smallest):
                    return False
                obstacles.append(placed)

        previous_position = item.position
        previous_rotation_type = item.rotation_type
        item.position = pivot

        for rotation_type in item.allowed_rotations:
            item.rotation_type = rotation_type
            dimension = item.get_dimension()
            if (
                self.width < pivot[0] + dimension[0]
                or self.height < pivot[1] + dimension[1]
                or self.depth < pivot[2] + dimension[2]
            ):
                continue

            if any(intersect(placed, item) for placed in obstacles):
                continue

            if self.get_total_weight() + item.weight > self.max_weight:
                break

            self.items.append(item)
            return True

        item.position = previous_position
        item.rotation_type = previous_rotation_type

        return False

    def _clear_packed_items(self) -> None:
        """Undo the previous pack(), keeping items placed directly with put_item()."""
        in_bin = {id(item) for item in self.items}
        packed = {id(item) for item in self._packed_items}
        # In place, because the packer that distributed them reads this same list.
        self._packed_items[:] = [i for i in self._packed_items if id(i) in in_bin]

        self.items = [item for item in self.items if id(item) not in packed]
        self.unfitted_items = []
        self._packed_items = []


class Packer:
    # A distribution takes the placed items out of self.items. This is what the next
    # pack() needs to take them back: its input, its leftovers and what each bin got.
    _distribution_input: Sequence[Item] = ()
    _distribution_leftovers: Sequence[Item] = ()
    _distributed: Sequence[tuple[Bin, Sequence[Item]]] = ()

    def __init__(self) -> None:
        self.bins: list[Bin] = []
        self.items: list[Item] = []
        self.unfit_items: list[Item] = []
        self.total_items = 0

    def add_bin(self, bin: Bin) -> None:
        return self.bins.append(bin)

    def add_item(self, item: Item) -> None:
        self.total_items = len(self.items) + 1

        return self.items.append(item)

    def pack_to_bin(self, bin: Bin, item: Item) -> None:
        fitted = False

        if not bin.items:
            response = bin.put_item(item, list(START_POSITION))

            if not response:
                bin.unfitted_items.append(item)

            return

        for axis in range(0, 3):
            items_in_bin = bin.items

            for ib in items_in_bin:
                pivot = [0, 0, 0]
                w, h, d = ib.get_dimension()
                if axis == Axis.WIDTH:
                    pivot = [ib.position[0] + w, ib.position[1], ib.position[2]]
                elif axis == Axis.HEIGHT:
                    pivot = [ib.position[0], ib.position[1] + h, ib.position[2]]
                elif axis == Axis.DEPTH:
                    pivot = [ib.position[0], ib.position[1], ib.position[2] + d]

                if bin.put_item(item, pivot):
                    fitted = True
                    break
            if fitted:
                break

        if not fitted:
            bin.unfitted_items.append(item)

    def _take_back_items(self, keep_order: bool) -> None:
        """Empty the bins and queue again what earlier distributions put in them.

        Items that the caller took out of a bin are not queued again. With keep_order,
        the others go back to their place in the list without moving the rest.
        """
        bins = {id(bin) for bin in self.bins}
        for bin in self.bins:
            bin._clear_packed_items()

        leftovers = {id(item) for item in self._distribution_leftovers}
        queued_again = {id(item) for item in self.items} - leftovers
        elsewhere = []
        returned = []

        for bin, placed in self._distributed:
            if id(bin) not in bins:
                elsewhere.append((bin, placed))
                continue

            for item in placed:
                if id(item) not in queued_again:
                    returned.append(item)
                    queued_again.add(id(item))

        # Same order as last time, so that repeating a call gives the same result.
        order = {id(item): n for n, item in enumerate(self._distribution_input)}
        last = len(order)
        returned.sort(key=lambda item: order.get(id(item), last))
        if keep_order:
            for item in returned:
                position = order.setdefault(id(item), last)
                known = [order.get(id(queued)) for queued in self.items]
                after = [
                    n for n, p in enumerate(known) if p is not None and p > position
                ]
                before = [n for n, p in enumerate(known) if p is not None]
                index = after[0] if after else before[-1] + 1 if before else 0
                self.items.insert(index, item)
        else:
            self.items.extend(returned)
            self.items.sort(key=lambda item: order.get(id(item), last))

        self._distributed = elsewhere

    def _items_for(
        self, bin: Bin, is_last_bin: bool, placed_by_hand: set[int]
    ) -> list[Item]:
        """Return the items to try in one bin when every bin tries every item.

        Each bin needs its own positions, so all bins but the last take copies and
        the caller's items end up describing the last bin. Items placed by hand are
        always copied, because the original must not move.
        """
        in_bin = {id(item) for item in bin.items}
        queue = [item for item in self.items if id(item) not in in_bin]
        items: dict[int, Item] = {}  # an item queued twice is still one item
        for item in queue:
            use_original = is_last_bin and id(item) not in placed_by_hand
            items.setdefault(id(item), item if use_original else copy(item))

        return [items[id(item)] for item in queue]

    def pack(
        self,
        bigger_first: bool = False,
        distribute_items: bool = False,
        number_of_decimals: int = DEFAULT_NUMBER_OF_DECIMALS,
        *,
        bin_order: Order | None = None,
        item_order: Order | None = None,
    ) -> None:
        """Pack the items into the bins.

        bin_order and item_order say what goes first. They follow bigger_first unless
        given, and "unchanged" keeps the current order of the list.
        """
        default: Order = "bigger_first" if bigger_first else "smaller_first"
        bin_order = default if bin_order is None else bin_order
        item_order = default if item_order is None else item_order
        for option, order in (("bin_order", bin_order), ("item_order", item_order)):
            if order not in get_args(Order):
                raise ValueError(
                    f"{option} must be one of {get_args(Order)}, got {order!r}"
                )

        self._take_back_items(keep_order=item_order == "unchanged")

        # Items placed directly with put_item() stay where the caller put them.
        placed_by_hand = {id(item) for bin in self.bins for item in bin.items}

        for bin in self.bins:
            bin.format_numbers(number_of_decimals)

        for item in self.items:
            item.format_numbers(number_of_decimals)
            if id(item) not in placed_by_hand:
                item.position = list(START_POSITION)
                item.rotation_type = RotationType.RT_WHD

        if bin_order != "unchanged":
            self.bins.sort(
                key=lambda bin: bin.get_volume(), reverse=bin_order == "bigger_first"
            )
        if item_order != "unchanged":
            self.items.sort(
                key=lambda item: item.get_volume(), reverse=item_order == "bigger_first"
            )

        # The same bin can be in the packer more than once.
        bins = list({id(bin): bin for bin in self.bins}.values())

        if distribute_items:
            self._distribute(bins, placed_by_hand)
            return

        for bin in bins:
            is_last_bin = bin is bins[-1]
            self._pack_items(bin, self._items_for(bin, is_last_bin, placed_by_hand))

    def _pack_items(self, bin: Bin, items: list[Item]) -> None:
        already_in_bin = len(bin.items)
        try:
            for item in items:
                self.pack_to_bin(bin, item)
        finally:
            bin._packed_items = bin.items[already_in_bin:]

    def _distribute(self, bins: list[Bin], placed_by_hand: set[int]) -> None:
        self.items[:] = [i for i in self.items if id(i) not in placed_by_hand]
        self._distribution_input = self._distribution_leftovers = tuple(self.items)
        placed: set[int] = set()

        for bin in bins:
            # An item queued twice is still one item, so it goes to one bin.
            pending = [item for item in self.items if id(item) not in placed]
            try:
                self._pack_items(bin, pending)
            finally:
                # Also after an error, so that the next pack() finds every item.
                self._distributed = [*self._distributed, (bin, bin._packed_items)]
                for item in bin._packed_items:
                    self.items.remove(item)
                    placed.add(id(item))
                self._distribution_leftovers = tuple(self.items)
