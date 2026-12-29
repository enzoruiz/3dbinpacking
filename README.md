3D Bin Packing
====

[![CI](https://github.com/enzoruiz/3dbinpacking/actions/workflows/ci.yml/badge.svg)](https://github.com/enzoruiz/3dbinpacking/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/py3dbp)](https://pypi.org/project/py3dbp/)
[![Python versions](https://img.shields.io/pypi/pyversions/py3dbp)](https://pypi.org/project/py3dbp/)

py3dbp finds where to put box-shaped items inside bins: boxes, pallets, trucks or containers.
It checks every result before it gives it to you, and it tells you when the result is proved to be the best one.

Do you use version 1.x? The API is new in 2.0. Read [MIGRATION.md](https://github.com/enzoruiz/3dbinpacking/blob/master/MIGRATION.md) first.

## Install

```sh
pip install py3dbp
```

Requires Python 3.11 or newer. It needs no other packages.

## Example

```python
from py3dbp import Bin, Item, pack

shoes = Item("shoes", 30, 20, 12, weight=1.5)  # name, width, height, depth
book = Item("book", 24, 17, 3, weight=0.8)
lamp = Item("lamp", 15, 28, 15, weight=2)
box = Bin("box", 40, 30, 30, max_weight=20)

items = [shoes] * 4 + [book] * 2 + [lamp]
result = pack(items, [box] * 5)

print(f"{result.bins_used} bins used, best possible: {result.is_optimal}")
for packed in result.bins:
    print(f"{packed.bin.name}, {packed.volume_usage:.0%} full")
    for placement in packed.placements:
        x, y, z = placement.position
        print(f"  {placement.item.name} at ({x}, {y}, {z})")
```

It prints:

```text
2 bins used, best possible: True
box, 87% full
  shoes at (0, 0, 0)
  shoes at (20, 0, 0)
  shoes at (0, 0, 12)
  shoes at (20, 0, 12)
  book at (0, 0, 27)
  book at (17, 0, 27)
box, 18% full
  lamp at (0, 0, 0)
```

The next examples continue from this one.

## Items

```python
from py3dbp import UPRIGHT_ROTATIONS, Rotation

Item("vase", 10, 25, 10, weight=1, rotations=UPRIGHT_ROTATIONS)
Item("sign", 60, 40, 2, weight=1, rotations=[Rotation.WHD])
Item("glass", 10, 10, 10, weight=1, stackable=False)
Item("crate", 40, 30, 30, weight=9, max_weight_on_top=20)
```

- **Sizes** use any unit, but the same one for items and bins. They must be greater than 0.
- **`weight`** is optional. The default is 0.
- **`rotations`** says how the item can turn. By default, it can turn in every direction. With `UPRIGHT_ROTATIONS` its height stays vertical. `[Rotation.WHD]` means no rotation.
- **`stackable=False`** means that nothing can be above the item, not even with a gap.
- **`max_weight_on_top`** is the weight that the item can hold, counting the whole stack above it. An item that rests on several others splits its weight among them, by contact area. An item that floats puts no weight on others, so use this together with `min_support`.

Items and bins never change. You can use the same object many times: `[shoes] * 4` is four pairs of shoes.

Numbers can be `int`, `float`, `str` or `Decimal`. They are used as you write them and never rounded: `0.1` is exactly one tenth. The numbers in the result are `Decimal`. Use `float()` to mix them with floats.

## Bins

```python
small = Bin("small", 20, 20, 20, cost=3)
large = Bin("large", 40, 20, 20, max_weight=50, cost=5)

bins = [small] * 4 + [large] * 2
```

- Each bin in the list can be used once. To have several equal ones, repeat it: `[small] * 4`.
- **`max_weight`** is optional. Without it, there is no limit.
- **`cost`** is what you pay for using the bin. The default is 1, so the total cost is the number of bins.

## Goals

Every goal first places as much volume as possible. Then:

- **`Goal.FEWEST_BINS`** (the default) looks for the lowest total cost. If you do not set `cost`, that means the fewest bins.
- **`Goal.FILL_BIN`** uses only one bin of the list: the one where the most volume fits. If there is a tie, it looks for the cheapest one.

```python
from py3dbp import Goal

cubes = [Item("cube", 10, 10, 10)] * 20

cheapest = pack(cubes, bins)
print([packed.bin.name for packed in cheapest.bins], cheapest.cost)

one_bin = pack(cubes, bins, goal=Goal.FILL_BIN)
print([packed.bin.name for packed in one_bin.bins], len(one_bin.unplaced))
```

```text
['small', 'large'] 8
['large'] 4
```

## See it in 3D

`to_html()` returns a web page with all the bins in 3D. Save it and open it in any browser:

```python
from pathlib import Path

Path("result.html").write_text(result.to_html())
```

![The page of a result, with a bin in 3D and the list of its items](https://raw.githubusercontent.com/enzoruiz/3dbinpacking/master/docs/result-page.png)

The page is one file that needs nothing else: no internet, no Python and no other packages. You can send it to the person who fills the bins. There they can:

- **Turn the bin** with the mouse, one finger or the arrows, and zoom with the wheel or two fingers.
- **Find an item**: click it in the bin or in the list. The others become transparent, and its position and size are shown.
- **Go step by step**: move the slider to see the items one by one, from the bottom up. This order does not consider the door of a truck or the unloading.
- **See inside**: hide some kinds of items, or make all of them transparent.

For only one bin, use `result.bins[0].to_html()`.

## Keep items from floating

By default, items can float. `min_support` is the part of its base, from 0 to 1, that each item needs to have on the floor or on other items.

```python
result = pack(items, [box] * 5, min_support=0.8)
```

The height is the vertical axis. A high `min_support` can leave more items out or use more bins.

## Give it more time

Without a time limit, `pack()` is fast, and the same input always gives the same result. With `time_limit`, in seconds, it uses that time to look for a better result or for a proof that there is none. It stops before if it finds the proof.

```python
result = pack(items, [box] * 5, time_limit=10)
```

## Read the result

```python
result.is_complete  # True if every item has a place
result.unplaced  # the items without a place
result.bins_used
result.cost
result.placed_volume

for packed in result.bins:  # only the used bins
    packed.bin  # the Bin that you gave
    packed.volume_usage  # from 0.0 to 1.0
    packed.used_volume
    packed.total_weight

    for placement in packed.placements:
        placement.item  # the Item that you gave
        placement.position  # its lowest corner: x, y, z
        placement.size  # after the rotation: along the width, height and depth
        placement.rotation
```

A position starts at (0, 0, 0), a corner on the floor of the bin. `x` goes along the width, `y` goes up along the height and `z` goes along the depth.

**Empty spaces.** `empty_spaces()` returns the largest empty spaces of a bin, the biggest first. They can overlap, so do not add up their volumes.

```python
space = result.bins[0].empty_spaces()[0]
print(space.position, space.size, space.volume)
```

**JSON.** `to_dict()` describes the whole result, or one bin, with values that `json` accepts.

```python
import json

text = json.dumps(result.to_dict())
```

**Image.** `plot()` draws one bin with matplotlib. Install it with `pip install "py3dbp[plot]"`.

```python
figure = result.bins[0].plot()
figure.savefig("bin.png")
```

To open a window instead, call `matplotlib.pyplot.show()` after `plot()`.

## How you know it is right

**The result is correct.** Before `pack()` returns, a separate check goes over the whole result: nothing overlaps, everything is inside its bin, every limit is respected and no item is lost or repeated. If it ever finds a mistake, you get a `PackingError` and not a wrong result.

You can run the same check yourself:

```python
from py3dbp import find_problems

result.is_valid  # True
result.check()  # a list of problems in plain English: empty if all is right
find_problems(result)  # the same list
```

To check a single bin, use `find_bin_problems(packed, min_support)`.

**The result is the best one, when there is a proof.** `result.is_optimal` is `True` only if it is proved that no other packing is better.

- `False` means "not proved". It does not mean "not optimal": the result can still be the best one.
- "Better" is about the placed volume first and the cost second. It is not about other things, such as how the weight is spread.
- It is for the options that you used. With other rotations, another `min_support` or another goal, there can be a better result.

Without a proof, two numbers tell you how far the result can be from the best one:

- **`volume_bound`**: no packing places more volume than this. Compare it with `placed_volume`.
- **`cost_bound`**: no packing that places at least the same volume costs less than this. Compare it with `cost`.

For example, if `cost` is 5 and `cost_bound` is 4, a packing with a cost of 4 may exist, but not one with a cost of 3.

## Known limits

- With many items, there is often no proof. The result is still checked.
- Items can float, unless you use `min_support`.
- You cannot fix items in place or add shelves yet.
- With `time_limit`, the result depends on how fast the computer is.
- Without a limit, `pack()` usually takes less than half a second. A shorter `time_limit` can give a worse result.
- `time_limit` is approximate. A first answer and the final check always finish, even if they need more time.

## How good it is

See [benchmarks](https://github.com/enzoruiz/3dbinpacking/blob/master/benchmarks/README.md).

## Changes

See the [changelog](https://github.com/enzoruiz/3dbinpacking/blob/master/CHANGELOG.md).

## Contributing

See [CONTRIBUTING.md](https://github.com/enzoruiz/3dbinpacking/blob/master/CONTRIBUTING.md).

## Credit

Version 1.x, where this library started, was based on these projects and this paper:

* https://github.com/bom-d-van/binpacking
* https://github.com/gedex/bp3d
* [Optimizing three-dimensional bin packing through simulation](https://github.com/enzoruiz/3dbinpacking/blob/master/erick_dube_507-034.pdf)

## License

[MIT](https://github.com/enzoruiz/3dbinpacking/blob/master/LICENSE)
