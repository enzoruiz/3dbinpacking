from bisect import bisect_left
from collections.abc import Iterable, Sequence
from copy import copy
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal, localcontext
from typing import TYPE_CHECKING, Any, Literal, get_args

from .auxiliary_methods import (
    FLOAT_NOISE,
    boxes_overlap,
    check_fraction,
    check_number,
    get_shared_base,
    intersect,
    is_same_height,
    round_input,
    set_to_decimal,
    to_decimal,
)
from .constants import Axis, RotationType

if TYPE_CHECKING:
    from matplotlib.figure import Figure

DEFAULT_NUMBER_OF_DECIMALS = 3
EXACT_NUMBER_OF_DECIMALS = 15
START_POSITION: list[Any] = [0, 0, 0]

# Sizes and weights hold the caller's value until format_numbers() turns them into
# Decimal, so those attributes are typed as Any.
Number = int | float | str | Decimal

Order = Literal["smaller_first", "bigger_first", "unchanged"]


def needs_decimal(value: Any) -> bool:
    return isinstance(value, float | str)


def to_exact(values: Iterable[Any]) -> list[Any]:
    return [to_decimal(v) if needs_decimal(v) else v for v in values]


def multiply_sizes(box: "Item | Bin") -> Decimal:
    return to_decimal(box.width) * to_decimal(box.height) * to_decimal(box.depth)


class Item:
    allowed_rotations: Sequence[int] = RotationType.ALL
    stackable = True
    max_weight_on_top: Any = None

    def __init__(
        self,
        name: str,
        width: Number,
        height: Number,
        depth: Number,
        weight: Number,
        allowed_rotations: Iterable[int] = RotationType.ALL,
        *,
        stackable: bool = True,
        max_weight_on_top: Number | None = None,
    ) -> None:
        """Describe one item.

        With stackable=False, nothing can be above it, not even with a gap.
        max_weight_on_top limits the weight it holds, counting the whole stack.
        """
        rotations = list(allowed_rotations)
        if not rotations or any(r not in RotationType.ALL for r in rotations):
            raise ValueError(
                "allowed_rotations needs one or more RotationType values, "
                f"got {rotations}"
            )
        for field, size in (("width", width), ("height", height), ("depth", depth)):
            check_number(name, field, size)
        check_number(name, "weight", weight, allow_zero=True)
        if max_weight_on_top is not None:
            check_number(name, "max_weight_on_top", max_weight_on_top, allow_zero=True)

        self.name = name
        self.width: Any = width
        self.height: Any = height
        self.depth: Any = depth
        self.weight: Any = weight
        self.allowed_rotations = rotations
        self.stackable = stackable
        self.max_weight_on_top = max_weight_on_top
        self.rotation_type = 0
        self.position: list[Any] = list(START_POSITION)
        self.number_of_decimals = DEFAULT_NUMBER_OF_DECIMALS

    def format_numbers(self, number_of_decimals: int) -> None:
        # Rounding up keeps an item from fitting where the real one would not.
        self.width = round_input(self.width, number_of_decimals, ROUND_CEILING)
        self.height = round_input(self.height, number_of_decimals, ROUND_CEILING)
        self.depth = round_input(self.depth, number_of_decimals, ROUND_CEILING)
        self.weight = round_input(self.weight, number_of_decimals, ROUND_CEILING)
        if self.max_weight_on_top is not None:
            self.max_weight_on_top = round_input(
                self.max_weight_on_top, number_of_decimals, ROUND_FLOOR
            )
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

    def _is_exact(self) -> bool:
        numbers = (
            self.width,
            self.height,
            self.depth,
            self.weight,
            self.max_weight_on_top,
        )
        return not any(needs_decimal(number) for number in numbers)

    def _make_exact(self) -> None:
        """Make the item compatible with a packed bin, without rounding it."""
        for field in ("width", "height", "depth", "weight", "max_weight_on_top"):
            (value,) = to_exact([getattr(self, field)])
            setattr(self, field, value)
        self.position = to_exact(self.position)

    def _describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "width": float(self.width),
            "height": float(self.height),
            "depth": float(self.depth),
            "weight": float(self.weight),
        }

    def to_dict(self) -> dict[str, Any]:
        """Describe a placed item with values that json accepts.

        width, height and depth are the original ones. dimensions are the space used
        along each axis after the rotation.
        """
        return {
            **self._describe(),
            "position": [float(value) for value in self.position],
            "rotation_type": self.rotation_type,
            "dimensions": [float(value) for value in self.get_dimension()],
        }


def get_height(item: Item) -> Any:
    return item.position[Axis.HEIGHT]


def get_top(item: Item) -> Any:
    return item.position[Axis.HEIGHT] + item.get_dimension()[Axis.HEIGHT]


def get_state(items: list[Item]) -> list[Any]:
    """Return everything that the weight on each item depends on."""
    return [
        (id(item), item.weight, *item.position, *item.get_dimension()) for item in items
    ]


class Stack:
    """The weight that each item holds, by its id.

    An item passes its weight, and what it holds, to the items right below it. Each
    one gets a part in proportion to the area they share.
    """

    def __init__(self, items: list[Item]) -> None:
        self.state = get_state(items)
        self.by_top = sorted(items, key=get_top)
        self.tops = [get_top(item) for item in self.by_top]
        self.weights = {id(item): Decimal(0) for item in items}

        # From top to bottom, so that each item already has everything it holds.
        for item in sorted(items, key=get_height, reverse=True):
            weight = self.weights[id(item)] + to_decimal(item.weight)
            for below, part in self._split(item, weight):
                self.weights[id(below)] += part

    def __reduce__(self) -> tuple[Any, ...]:
        # The ids are only good for these items, so a copied or saved bin gets None.
        return type(None), ()

    def _split(self, item: Item, weight: Decimal) -> list[tuple[Item, Decimal]]:
        height = get_height(item)
        if height == 0:
            return []

        dimension = item.get_dimension()
        areas = []
        noise = abs(height) * FLOAT_NOISE
        for n in range(bisect_left(self.tops, height - noise), len(self.tops)):
            if not is_same_height(self.tops[n], height):
                break

            below = self.by_top[n]
            if get_height(below) >= height:
                continue  # so thin that its top is at the same height as its base

            area = get_shared_base(
                below.position, below.get_dimension(), item.position, dimension
            )
            if area:
                areas.append((below, to_decimal(area)))

        total_area = sum((area for _, area in areas), Decimal(0))
        return [(below, weight * area / total_area) for below, area in areas]

    def get_weights_with(self, item: Item) -> dict[int, Decimal]:
        """Return the weights that change if an item with nothing on top is added."""
        added: dict[int, Decimal] = {}
        pending = {id(item): (item, to_decimal(item.weight))}
        while pending:
            # The highest one first, so that it already has everything it holds.
            highest = max(pending, key=lambda key: get_height(pending[key][0]))
            current, weight = pending.pop(highest)
            for below, part in self._split(current, weight):
                _, previous = pending.get(id(below), (below, Decimal(0)))
                pending[id(below)] = (below, previous + part)
                added[id(below)] = added.get(id(below), Decimal(0)) + part

        return {key: self.weights[key] + part for key, part in added.items()}


def holds_too_much(item: Item, weight: Decimal) -> bool:
    return weight > to_decimal(item.max_weight_on_top) * (1 + FLOAT_NOISE)


class Bin:
    # The part of items placed by the last pack(). A packer that distributes items
    # shares this list, so it can tell later which ones were still in the bin.
    _packed_items: "list[Item]" = []

    # The supported part of its base that an item needs. Only pack() sets it.
    _min_support = Decimal(0)

    # The last one used, to not add up all the weights for every position.
    _stack: Stack | None = None

    def __init__(
        self,
        name: str,
        width: Number,
        height: Number,
        depth: Number,
        max_weight: Number,
    ) -> None:
        for field, size in (("width", width), ("height", height), ("depth", depth)):
            check_number(name, field, size)
        check_number(name, "max_weight", max_weight, allow_zero=True)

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
        total_weight = sum((to_decimal(item.weight) for item in self.items), Decimal(0))

        return set_to_decimal(total_weight, self.number_of_decimals)

    def get_used_volume(self) -> Decimal:
        # Without rounding each item, so many small ones add up correctly.
        return sum((multiply_sizes(item) for item in self.items), Decimal(0))

    def get_volume_usage(self) -> float:
        """Return the used part of the bin, from 0.0 (empty) to 1.0 (full)."""
        volume = multiply_sizes(self)
        return float(self.get_used_volume() / volume) if volume else 0.0

    def to_dict(self) -> dict[str, Any]:
        """Describe the bin and its items with values that json accepts."""
        return {
            "name": self.name,
            "width": float(self.width),
            "height": float(self.height),
            "depth": float(self.depth),
            "max_weight": float(self.max_weight),
            "total_weight": float(self.get_total_weight()),
            "volume_usage": self.get_volume_usage(),
            "items": [item.to_dict() for item in self.items],
            "unfitted_items": [item._describe() for item in self.unfitted_items],
        }

    def plot(self) -> "Figure":
        """Draw the bin and its items in 3D. Needs `pip install "py3dbp[plot]"`."""
        from .plotting import plot_bin

        return plot_bin(self)

    def remove_item(self, item: Item) -> None:
        """Take an item out of the bin. The other items stay where they are."""
        if not any(placed is item for placed in self.items):
            raise ValueError(f"{item.name} is not in bin {self.name}")

        self.items = [placed for placed in self.items if placed is not item]

    def clear(self) -> None:
        """Empty the bin, including the items placed with put_item()."""
        self.items = []
        self.unfitted_items = []

    def put_item(self, item: Item, pivot: list[Any]) -> bool:
        # An item is one physical object, so it cannot be in the bin twice.
        if any(placed is item for placed in self.items):
            return False

        # pack() turns the numbers of the bin into Decimal. Before that, or with an item
        # that still has floats, try with exact copies: floats would add noise.
        is_packed = all(
            isinstance(size, Decimal) for size in (self.width, self.height, self.depth)
        )
        if is_packed and item._is_exact() and not any(map(needs_decimal, pivot)):
            return self._place(item, pivot)

        exact_item = copy(item)
        exact_item._make_exact()
        if not self._exact_copy()._place(exact_item, to_exact(pivot)):
            return False

        item.position = pivot
        item.rotation_type = exact_item.rotation_type
        if is_packed:
            item._make_exact()
        self.items.append(item)
        return True

    def _get_exact_weight(self) -> Decimal:
        """Return the total weight without rounding it to number_of_decimals.

        Items placed by hand can have more decimals than the bin.
        """
        exact = copy(self)
        exact.number_of_decimals = max(
            self.number_of_decimals, EXACT_NUMBER_OF_DECIMALS
        )
        with localcontext(prec=60):  # room for large weights with that many decimals
            return to_decimal(exact.get_total_weight())

    def _exact_copy(self) -> "Bin":
        exact = copy(self)
        for field in ("width", "height", "depth", "max_weight"):
            setattr(exact, field, to_decimal(getattr(self, field)))
        exact.items = [copy(item) for item in self.items]
        for item in exact.items:
            item._make_exact()
        return exact

    def _place(self, item: Item, pivot: list[Any]) -> bool:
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

            if self._min_support and not self._has_support(item):
                continue

            if not self._respects_stacking(item):
                continue

            weight = self._get_exact_weight() + to_decimal(item.weight)
            if weight > to_decimal(self.max_weight):
                break

            self.items.append(item)
            return True

        item.position = previous_position
        item.rotation_type = previous_rotation_type

        return False

    def _has_support(self, item: Item) -> bool:
        """Tell if enough of the base rests on the floor or on items right below it."""
        position, dimension = item.position, item.get_dimension()
        if position[Axis.HEIGHT] == 0:
            return True

        supported = Decimal(0)
        for placed in self.items:
            size = placed.get_dimension()
            top = placed.position[Axis.HEIGHT] + size[Axis.HEIGHT]
            if is_same_height(top, position[Axis.HEIGHT]):
                supported += get_shared_base(placed.position, size, position, dimension)

        base = dimension[Axis.WIDTH] * dimension[Axis.DEPTH]
        return bool(supported >= base * (self._min_support - FLOAT_NOISE))

    def _respects_stacking(self, item: Item) -> bool:
        """Tell if an item can be added without breaking the limits of any item."""
        everything = [*self.items, item]
        if not all(other.stackable for other in everything):
            position, dimension = item.position, item.get_dimension()
            for placed in self.items:
                size = placed.get_dimension()
                if get_shared_base(placed.position, size, position, dimension):
                    is_above = position[Axis.HEIGHT] > placed.position[Axis.HEIGHT]
                    if not (placed if is_above else item).stackable:
                        return False

        if all(other.max_weight_on_top is None for other in everything):
            return True

        stack = self._get_stack()
        top, dimension = get_top(item), item.get_dimension()
        if any(
            is_same_height(top, get_height(placed))
            and get_shared_base(
                placed.position, placed.get_dimension(), item.position, dimension
            )
            for placed in self.items
        ):
            weights = Stack(everything).weights
        else:
            weights = stack.get_weights_with(item)

        # A change made by hand can leave an item over its limit. That only matters
        # here if the new item makes it worse.
        return not any(
            other.max_weight_on_top is not None
            and id(other) in weights
            and holds_too_much(other, weights[id(other)])
            and weights[id(other)] > stack.weights.get(id(other), 0)
            for other in everything
        )

    def _get_stack(self) -> Stack:
        # Most tries of pack() find the bin as it was, so they can share the stack.
        if self._stack is None or self._stack.state != get_state(self.items):
            self._stack = Stack(self.items)

        return self._stack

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

    def to_dict(self) -> dict[str, Any]:
        """Describe the result of pack() with values that json accepts."""
        return {
            "bins": [bin.to_dict() for bin in self.bins],
            "unfit_items": [item._describe() for item in self.unfit_items],
        }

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
    ) -> list[tuple[Item, Item]]:
        """Pair each queued item with the one to try in a bin, in the default mode.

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

        return [(item, items[id(item)]) for item in queue]

    def pack(
        self,
        bigger_first: bool = False,
        distribute_items: bool = False,
        number_of_decimals: int = DEFAULT_NUMBER_OF_DECIMALS,
        *,
        bin_order: Order | None = None,
        item_order: Order | None = None,
        min_support: Number = 0,
    ) -> None:
        """Pack the items into the bins.

        bin_order and item_order say what goes first. They follow bigger_first unless
        given, and "unchanged" keeps the current order of the list.

        min_support is the part of its base, from 0 to 1, that each item needs to have
        on the floor or on other items. With 0, items can float.
        """
        default: Order = "bigger_first" if bigger_first else "smaller_first"
        bin_order = default if bin_order is None else bin_order
        item_order = default if item_order is None else item_order
        for option, order in (("bin_order", bin_order), ("item_order", item_order)):
            if order not in get_args(Order):
                raise ValueError(
                    f"{option} must be one of {get_args(Order)}, got {order!r}"
                )
        support = check_fraction("min_support", min_support)

        self._take_back_items(keep_order=item_order == "unchanged")

        # Items placed directly with put_item() stay where the caller put them.
        placed_by_hand = {id(item) for bin in self.bins for item in bin.items}

        for bin in self.bins:
            bin.format_numbers(number_of_decimals)

            for item in bin.items:
                item._make_exact()

        for item in self.items:
            # Rounding up an item placed by hand could push it into its neighbors.
            if id(item) not in placed_by_hand:
                item.format_numbers(number_of_decimals)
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
            self._distribute(bins, placed_by_hand, support)
            return

        fitted = set(placed_by_hand)
        for bin in bins:
            pairs = self._items_for(bin, bin is bins[-1], placed_by_hand)
            self._pack_items(bin, [item for _, item in pairs], support)
            packed = {id(item) for item in bin._packed_items}
            fitted |= {id(queued) for queued, item in pairs if id(item) in packed}

        self.unfit_items = []
        for item in self.items:
            # Only the first unit of an item queued twice can be in a bin.
            if id(item) in fitted:
                fitted.remove(id(item))
            else:
                self.unfit_items.append(item)

    def _pack_items(self, bin: Bin, items: list[Item], min_support: Decimal) -> None:
        already_in_bin = len(bin.items)
        bin._min_support = min_support
        try:
            for item in items:
                self.pack_to_bin(bin, item)
        finally:
            del bin._min_support  # back to the default, for put_item()
            bin._stack = None
            bin._packed_items = bin.items[already_in_bin:]

    def _distribute(
        self, bins: list[Bin], placed_by_hand: set[int], min_support: Decimal
    ) -> None:
        self.items[:] = [i for i in self.items if id(i) not in placed_by_hand]
        self._distribution_input = self._distribution_leftovers = tuple(self.items)
        placed: set[int] = set()

        for bin in bins:
            # An item queued twice is still one item, so it goes to one bin.
            pending = [item for item in self.items if id(item) not in placed]
            try:
                self._pack_items(bin, pending, min_support)
            finally:
                # Also after an error, so that the next pack() finds every item.
                self._distributed = [*self._distributed, (bin, bin._packed_items)]
                for item in bin._packed_items:
                    self.items.remove(item)
                    placed.add(id(item))
                self._distribution_leftovers = tuple(self.items)

        self.unfit_items = list(self.items)
