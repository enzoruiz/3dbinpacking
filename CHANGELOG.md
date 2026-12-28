# Changelog

This project follows [Semantic Versioning](https://semver.org/).

## Unreleased

### Added
- Type hints, shipped with a `py.typed` marker.
- Automated tests, linting and releases.

### Changed
- Python 3.11 or newer is required. Older versions keep installing 1.1.2.
- Packaging moved from `setup.py` to `pyproject.toml`.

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
