# Changelog

A short summary of what each version brings. Newest first.

## 1.4.1 (not released yet)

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
