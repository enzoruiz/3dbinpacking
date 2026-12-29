# From 1.x to 2.0

Version 2.0 has a new API. Code written for 1.x needs changes.

If you cannot change it now, stay on 1.x: `pip install "py3dbp<2"`.

## The main change

There is no `Packer`. You call the function `pack()` with a list of items and a list of bins, and it returns a result. Your items and bins do not change.

Before:

```python 1.x
from py3dbp import Bin, Item, Packer, RotationType

packer = Packer()
packer.add_bin(Bin("small", 20, 20, 20, 50))
packer.add_bin(Bin("large", 40, 20, 20, 50))
for n in range(20):
    packer.add_item(Item(f"cube {n}", 10, 10, 10, 1))
packer.add_item(Item("vase", 10, 15, 10, 1, allowed_rotations=RotationType.UPRIGHT))

packer.pack(bigger_first=True, distribute_items=True)

for bin in packer.bins:
    print(bin.name, bin.get_volume_usage())
    for item in bin.items:
        print(item.name, item.position, item.get_dimension())
for item in packer.unfit_items:
    print("not packed:", item.name)
```

After:

```python
from py3dbp import UPRIGHT_ROTATIONS, Bin, Item, pack

bins = [Bin("small", 20, 20, 20, 50), Bin("large", 40, 20, 20, 50)]
items = [Item(f"cube {n}", 10, 10, 10, 1) for n in range(20)]
items.append(Item("vase", 10, 15, 10, 1, rotations=UPRIGHT_ROTATIONS))

result = pack(items, bins)

for packed in result.bins:
    print(packed.bin.name, packed.volume_usage)
    for placement in packed.placements:
        print(placement.item.name, placement.position, placement.size)
for item in result.unplaced:
    print("not packed:", item.name)
```

## Things to know

- **`pack()` now shares the items among the bins.** In 1.x that was `distribute_items=True`, and the default was to try each bin separately.
- **To try each bin separately**, as with `distribute_items=False`, call `pack()` once for each bin:

  ```python
  from py3dbp import Goal

  results = [pack(items, [bin], goal=Goal.FILL_BIN) for bin in bins]

  for bin, result in zip(bins, results):
      print(bin.name, result.is_complete, len(result.unplaced))
  ```

- **`result.bins` has only the used bins**, in the order that you gave them. In 1.x, `packer.bins` also had the empty ones.
- **`put_item()` is now `fixed`, since 2.1.** Say where the item is when you create the bin: `Bin("box", 9, 9, 9, fixed=[Placement(item, (0, 0, 0))])`. `pack()` puts the others around it.
- **`remove_item()` and `clear()` are gone.** Create the bin again without the item.
- **You cannot choose what goes first.** `bigger_first`, `bin_order` and `item_order` are gone. To prefer some bins, give them a lower `cost`.
- **Nothing is rounded.** `number_of_decimals` is gone, and all the numbers are used as you write them. In Python, `0.1 + 0.2` is `0.30000000000000004`, so an item of that width does not fit in a bin of width `0.3`. If you calculate your sizes with floats, round them first or use `Decimal`.
- **The same object can be used many times.** `[item] * 3` is three items. In 1.x, the same object added three times was placed only once.
- **Items and bins cannot be changed after you create them.** Create a new one instead.
- **Equal items are equal.** Two items with the same name and values are the same for `==`. Give them different names if you need to know which one is which.

## Old and new names

### Packer

| 1.x | 2.0 |
| --- | --- |
| `Packer()` | Gone. Call `pack(items, bins)`. |
| `packer.add_bin(bin)` | Put the bin in the list of bins. |
| `packer.add_item(item)` | Put the item in the list of items. |
| `packer.pack(...)` | `result = pack(items, bins, ...)` |
| `packer.pack_to_bin(bin, item)` | Gone, without a replacement. |
| `packer.bins` | `result.bins` for the used ones, `result.given_bins` for all. |
| `packer.items` | `result.items`: all the items that you gave. |
| `packer.unfit_items` | `result.unplaced` |
| `packer.total_items` | `len(result.items)` |
| `packer.to_dict()` | `result.to_dict()`, with other keys: see below. |

### Options of pack()

| 1.x | 2.0 |
| --- | --- |
| `bigger_first` | Gone. `pack()` looks for a good order by itself. |
| `bin_order` | Gone. Use `cost` to prefer some bins. |
| `item_order` | Gone, without a replacement. |
| `distribute_items=True` | This is what `pack()` does now. |
| `distribute_items=False` | `pack(items, [bin], goal=Goal.FILL_BIN)` for each bin. |
| `number_of_decimals` | Gone. Nothing is rounded. |
| `min_support` | `min_support`, with the same meaning. |

### Item

| 1.x | 2.0 |
| --- | --- |
| `Item(name, width, height, depth, weight)` | The same, but `weight` is optional. |
| `allowed_rotations=...` | `rotations=...`, always with its name. |
| `stackable`, `max_weight_on_top` | The same. |
| `item.name`, `.width`, `.height`, `.depth`, `.weight` | The same, but you cannot change them. |
| `item.allowed_rotations` | `item.rotations` |
| `item.position` | `placement.position` |
| `item.rotation_type` | `placement.rotation` |
| `item.get_dimension()` | `placement.size` |
| `item.get_volume()` | `item.volume` |
| `item.to_dict()` | `placement.to_dict()`, with other keys: see below. |
| `item.string()` | Gone. Print the values that you need. |
| `item.format_numbers()`, `item.number_of_decimals` | Gone. Nothing is rounded. |

### Bin

In 2.0, `bin` is what you give, and `packed` is one of `result.bins`: a used bin with its items.

| 1.x | 2.0 |
| --- | --- |
| `Bin(name, width, height, depth, max_weight)` | The same, but `max_weight` is optional. New: `cost`. |
| `bin.name`, `.width`, `.height`, `.depth`, `.max_weight` | The same, but you cannot change them. Also in `packed.bin`. |
| `bin.items` | `packed.placements`. Each one has an `item`. |
| `bin.unfitted_items` | `result.unplaced`. There is one list for the whole result. |
| `bin.get_volume()` | `bin.volume` |
| `bin.get_used_volume()` | `packed.used_volume` |
| `bin.get_volume_usage()` | `packed.volume_usage` |
| `bin.get_total_weight()` | `packed.total_weight` |
| `bin.plot()` | `packed.plot()`, or `result.to_html()` to see all the bins in the browser. |
| `bin.to_dict()` | `packed.to_dict()`, with other keys: see below. |
| `bin.string()` | Gone. Print the values that you need. |
| `bin.put_item()` | `Bin(..., fixed=[Placement(item, position)])`, since 2.1. |
| `bin.remove_item()`, `bin.clear()` | Gone. Create another bin. |
| `bin.format_numbers()`, `bin.number_of_decimals` | Gone. Nothing is rounded. |

### RotationType

| 1.x | 2.0 |
| --- | --- |
| `RotationType.RT_WHD`, `RT_HWD`, `RT_HDW`, `RT_DHW`, `RT_DWH`, `RT_WDH` | `Rotation.WHD`, `HWD`, `HDW`, `DHW`, `DWH`, `WDH`, with the same meaning. They are not numbers now. |
| `RotationType.ALL` | `ALL_ROTATIONS` |
| `RotationType.UPRIGHT` | `UPRIGHT_ROTATIONS` |

### Keys of to_dict()

| 1.x | 2.0 |
| --- | --- |
| `unfit_items` of the packer | `unplaced` |
| `items` of a bin | `placements` |
| `unfitted_items` of a bin | Gone. See `unplaced` in the whole result. |
| `name`, `width`, `height`, `depth`, `weight` of a placed item | The same keys, but inside `item`. |
| `position` | `position` |
| `dimensions` | `size` |
| `rotation_type`, a number such as `0` | `rotation`, a name such as `"WHD"` |

The 2.0 result has more keys, such as `cost` and `is_optimal`.
