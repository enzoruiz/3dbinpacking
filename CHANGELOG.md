# Changelog

A short summary of what each version brings. Newest first.

## Next version

- **New:** say what goes in first when not everything fits, with `Item(..., priority=1)`. 1 is what matters most, and the items without it go last. `priority_bounds` says how much of each priority can be placed at most, with what the result places of the ones before (#107).
- **New:** say what can be on top of an item with `Item(..., only_on_top=["glass"])`, and how many items with the same name can be in a stack with `Item(..., max_stack=4)` (#108).
- **New:** leave free room on the four sides of an item with `Item(..., gap=2)`, for air, padding or the hands of who loads it. Between two items the larger gap counts, and it is also the distance to the walls. `is_optimal` is `True` less often with it, and `empty_spaces()` does not leave out the gaps (#109).

## 2.3.0 (2026-12-31)

Know where the weight is, and put it in a good place. Code for 2.0, 2.1 and 2.2 works as it is, with the same results.

- **New:** know where the weight of each bin is with `center_of_gravity`, and say where it has to be with `Bin(..., balance=Balance(width=(0.4, 0.6), depth=(0.4, 0.6)))` (#95).
- **New:** give the two axles of a truck with `Bin(..., axles=[Axle(position, max_load, empty_load=0), ...])`, and none goes over its limit, also after each stop. `axle_loads` says what each one holds (#96).
- **New:** when an order needs several boxes, `pack(..., even_weight=True)` makes their weights alike, with the same boxes and the same cost (#97).
- **New:** know how much of the bin the load takes with `used_size` (#98).
- **New:** `to_html()` shows the used size of each bin. With `balance` or `axles` it also shows the center of gravity, where it can be, and the load of each axle with its limit. `plot()` draws the center too (#99).
- **New:** `Reason.BALANCE`, for an item that has room but would put the weight in a bad place (#95, #96).

## 2.2.0 (2026-12-30)

Know which boxes to buy, and in which order to load the truck. Code for 2.0 and 2.1 works as it is, with the same results.

- **New:** know which boxes to buy with `choose_bins(orders, bins, sizes)`. Give it your past orders and the boxes that you could buy, and it finds the few sizes that cost you less (#86).
- **New:** load a truck with several stops. Say where the door is with `Bin(..., door=Door.FRONT)`, and where each item goes out with `Item(..., stop=1)`. Nothing closes the way of what goes out first, and `placements` is the order to load (#87).
- **New:** `check()` also looks at that order. `to_dict()` has the `door` of each bin and the `stop` of each item (#87).
- **New:** `to_html()` and `plot()` show the door, and each stop with its color. In the page you can hide a stop, or color by kind of item (#88).

## 2.1.0 (2026-12-29)

Describe the real bin and the real rules: what is already inside, shelves, and what goes together. Code for 2.0 works as it is, with the same results.

- **New:** pack around what is already in a bin with `Bin(..., fixed=[Placement(item, position)])`. It replaces `put_item()` of 1.x (#73).
- **New:** put shelves in a bin with `shelves=[Shelf(height, thickness, max_weight)]`, and keep a part empty with `blocked=[Space(position, size)]` (#38, #74).
- **New:** keep items apart or together. Give them a `group`, and use `apart=[("food", "cleaning")]` and `together=["table"]` in `pack()` (#75).
- **New:** choose the bins of an item with `only_in=["Cold truck"]` (#75).
- **New:** know why an item has no place with `result.unplaced_reasons` (#76). `to_dict()` has the name of the reason, such as `"DOES_NOT_FIT"`.
- **New:** `to_html()` and `plot()` show what was already in the bin, the shelves and the blocked parts (#77).

## 2.0.0 (2026-12-29)

A new version, written again from the start. Every result is checked before you get it.

- **New:** one function, `pack(items, bins)`, gives you the whole result. There is no `Packer` now.
- **New:** use fewer bins, or cheaper ones if you give them a `cost` (#9, #19).
- **New:** fill one bin as much as possible with `goal=Goal.FILL_BIN`.
- **New:** `is_optimal` tells you when it is proved that no result is better.
- **New:** give it more time to find a better result with `time_limit`.
- **New:** see the whole result in 3D in the browser with `to_html()`. It is one page that you can send to anyone (#65).
- **New:** see the empty spaces of a bin with `empty_spaces()` (#28).
- **New:** check a result yourself with `result.check()`.
- **New:** use the same item or bin many times, for example `[box] * 5`.
- **Better:** sizes and weights are never rounded.

Before you update:

- Code for 1.x needs changes. Read the [migration guide](https://github.com/enzoruiz/3dbinpacking/blob/master/MIGRATION.md).
- `Packer` is gone. Use `pack()`.
- `pack()` now shares the items among the bins. Before, it tried each bin separately unless you used `distribute_items=True`.
- Positions are in the result, not in your items. Items and bins do not change.
- `bigger_first`, `bin_order`, `item_order`, `distribute_items` and `number_of_decimals` are gone.
- `put_item()`, `remove_item()` and `clear()` are gone, without a replacement yet.
- `RotationType` is now `Rotation`, and `allowed_rotations` is now `rotations`.
- `to_dict()` has other keys, and `string()` is gone.

## 1.4.1 (2026-12-28)

- **Fixed:** a bin with items placed by hand could go slightly over its weight limit.
- **Better:** packing with `max_weight_on_top` can be much faster.

## 1.4.0 (2026-12-28)

More realistic packing.

- **New:** keep items from floating with `pack(min_support=0.8)` (#24, #34, #35).
- **New:** mark fragile items with `stackable=False`, so nothing goes on top of them (#44).
- **New:** limit how much weight an item can hold with `max_weight_on_top` (#44).
- **New:** see a bin in 3D with `plot()`. Install it with `pip install "py3dbp[plot]"`.

## 1.3.0 (2026-12-28)

More control over how items are packed, and easier results.

- **New:** choose which rotations each item can use, for example to keep it upright (#26).
- **New:** choose the order of bins and items separately (#18).
- **New:** see how full each bin is with `get_volume_usage()`.
- **New:** take an item out of a bin with `remove_item()`, or empty it with `clear()` (#27).
- **New:** export the result with `to_dict()`, ready for JSON.
- **Fixed:** sizes and weights with decimals work with `put_item()`.
- **Fixed:** `packer.unfit_items` was always empty. It now lists the items that did not fit in any bin.

Before you update:

- Sizes of 0 or less, negative weights and infinite values now raise a `ValueError`. A weight of 0 is still valid.

## 1.2.0 (2026-12-28)

More reliable results, and faster.

- **Fixed:** item positions are now correct when you use several bins (#25).
- **Fixed:** you can call `pack()` again or reuse bins without leftovers from the previous run (#33).
- **Fixed:** items larger than the bin are no longer accepted because of rounding.
- **Better:** all rotations are tried, so more items can fit.
- **New:** type hints.

Before you update:

- Python 3.11 or newer is required.
- If your sizes have more than 3 decimals, raise `number_of_decimals`. Otherwise fewer items may fit than before.
- Create one `Item` per unit. With `distribute_items=True`, the same object added several times is now placed only once.

## 1.1.2 (2020-07-04)

- **Fixed:** wrong positions next to rotated items (#10).

## 1.1 (2020-04-24)

- **New:** choose how many decimals to use with `number_of_decimals`.
- **Fixed:** an item could be placed more than once in the same bin.

## 1.0.0 (2020-03-15)

- **New:** split the items among all the bins with `distribute_items`.
- **New:** see which items fit and which did not in each bin.
