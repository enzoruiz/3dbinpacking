# Changelog

This project follows [Semantic Versioning](https://semver.org/).

## Unreleased

### Added
- Type hints, shipped with a `py.typed` marker.
- Automated tests, linting and releases.

### Changed
- Python 3.11 or newer is required. Older versions keep installing 1.1.2.
- Packaging moved from `setup.py` to `pyproject.toml`.
- Sizes and weights are rounded up for items and down for bins, instead of to the
  nearest value. Sizes with more decimals than `number_of_decimals` can give other
  positions and fit fewer items than before; raise it to avoid that.
- With `distribute_items=False`, all bins but the last hold copies of the items.
- An `Item` object is one physical item: `put_item()` rejects it if it is already in
  the bin, and `distribute_items=True` places it in one bin only. Create one object
  per unit instead of adding the same object several times.
- Packing many items is faster. The internal helper `rect_intersect` was removed.

### Fixed
- Every bin keeps valid positions and rotations when several bins try the same items
  (#25).
- `pack()` can be called again, and bins can be reused in a new `Packer` (#33).
- All rotations are tried at each position, so more items can fit.
- An item larger than the bin is no longer accepted because of rounding.
- An item rejected by `put_item()` keeps its position and rotation.

## 1.1.2 - 2020-07-04

### Fixed
- Pivots use the rotated dimensions of the items already in the bin (#10, #11).

## 1.1 - 2020-04-24

### Added
- `number_of_decimals` option.

### Fixed
- An item is no longer placed more than once in the same bin (#8).

## 1.0.0 - 2020-03-15

### Added
- `distribute_items` option.
- Fitted and unfitted items for each bin.
