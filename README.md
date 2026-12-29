3D Bin Packing
====

[![CI](https://github.com/enzoruiz/3dbinpacking/actions/workflows/ci.yml/badge.svg)](https://github.com/enzoruiz/3dbinpacking/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/py3dbp)](https://pypi.org/project/py3dbp/)
[![Python versions](https://img.shields.io/pypi/pyversions/py3dbp)](https://pypi.org/project/py3dbp/)

3D Bin Packing implementation based on [this paper](https://github.com/enzoruiz/3dbinpacking/blob/master/erick_dube_507-034.pdf). The code is based on [gedex](https://github.com/gedex/bp3d) implementation in Go.

## Features
1. Sorting Bins and Items:
    ```[bigger_first=False/True]``` By default all the bins and items are sorted from the smallest to the biggest, also it can be vice versa, to make the packing in such ordering.
2. Item Distribution:
    - ```[distribute_items=True]``` From a list of bins and items, put the items in the bins that at least one item be in one bin that can be fitted. That is, distribute all the items in all the bins so that they can be contained.
    - ```[distribute_items=False]``` From a list of bins and items, try to put all the items in each bin and in the end it show per bin all the items that was fitted and the items that was not.
3. Number of decimals:
    ```[number_of_decimals=X]``` Define the limits of decimals of the inputs and the outputs. By default is 3.

## Install

```
pip install py3dbp
```

Requires Python 3.11 or newer.

## Basic Explanation

Bin and Items have the same creation params:
```
my_bin = Bin(name, width, height, depth, max_weight)
my_item = Item(name, width, height, depth, weight)
```
Sizes must be greater than 0 and weights cannot be negative. Otherwise you get a `ValueError`.

Packer have three main functions:
```
packer = Packer()           # PACKER DEFINITION

packer.add_bin(my_bin)      # ADDING BINS TO PACKER
packer.add_item(my_item)    # ADDING ITEMS TO PACKER

packer.pack()               # PACKING - by default (bigger_first=False, distribute_items=False, number_of_decimals=3)
```

Choose which rotations an item can use. `RotationType.UPRIGHT` lets it turn around but not tip over: its height stays vertical.
```
from py3dbp import Item, RotationType

Item(name, width, height, depth, weight, allowed_rotations=RotationType.UPRIGHT)
Item(name, width, height, depth, weight, allowed_rotations=[RotationType.RT_WHD])   # NO ROTATION
```

Protect fragile items. These limits also apply to `put_item()`.
```
Item(name, width, height, depth, weight, stackable=False)           # NOTHING ABOVE IT, NOT EVEN WITH A GAP
Item(name, width, height, depth, weight, max_weight_on_top=20)      # HOLDS UP TO 20, COUNTING THE WHOLE STACK
```
An item that rests on several others splits its weight among them, by contact area. An item that floats puts no weight on others, so use `max_weight_on_top` together with `min_support` (see below).

Choose what goes first, for bins and items separately: `"smaller_first"`, `"bigger_first"` or `"unchanged"` (keep the order of the list).
```
packer.pack(bin_order="smaller_first", item_order="bigger_first")
```

Keep items from floating. `min_support` is the part of its base, from 0 to 1, that each item needs to have on the floor or on other items. The default is 0: items can float. The vertical axis is the height.
```
packer.pack(min_support=0.8)    # AT LEAST 80% OF THE BASE IS SUPPORTED
```
Items that you place with `put_item()` are not checked.

After packing:
```
packer.bins                 # GET ALL BINS OF PACKER
my_bin.items                # GET ALL FITTED ITEMS IN EACH BIN
my_bin.unfitted_items       # GET ALL UNFITTED ITEMS IN EACH BIN
packer.unfit_items          # GET ALL ITEMS THAT DID NOT FIT IN ANY BIN

my_bin.get_volume_usage()   # USED PART OF THE BIN, FROM 0.0 TO 1.0
my_bin.get_used_volume()    # VOLUME OF ITS ITEMS
my_bin.get_total_weight()   # WEIGHT OF ITS ITEMS

packer.to_dict()            # THE WHOLE RESULT, READY FOR json.dumps() - also my_bin.to_dict() and my_item.to_dict()
```

See a bin in 3D. This needs matplotlib: `pip install "py3dbp[plot]"`.
```
figure = my_bin.plot()
figure.savefig("bin.png")   # SAVE IT
```
To open it in a window instead, call `matplotlib.pyplot.show()` after `plot()`.

Read positions and rotations from `my_bin.items`. With `distribute_items=False`, each bin has its own copies of the items, and only the last bin in `packer.bins` holds the objects you added.

With `distribute_items=True`, `packer.items` also keeps only the items that did not fit in any bin.

Calling `pack()` again empties the bins and packs their items again. Items that `pack()` did not place, such as those you put in a bin with `my_bin.put_item(item, position)`, stay in place.


To change a result by hand:
```
my_bin.remove_item(my_item)     # TAKE OUT ONE ITEM OF my_bin.items
my_bin.clear()                  # EMPTY THE BIN
my_bin.put_item(my_item, [0, 0, 0])     # ADD AN ITEM AT A POSITION - returns False if it does not fit
```

The other items do not move. These changes last until the next `pack()`, which starts over with the items it had placed. With `distribute_items=True`, items that you take out are not packed again.


## Usage

```
from py3dbp import Packer, Bin, Item

packer = Packer()

packer.add_bin(Bin('small-envelope', 11.5, 6.125, 0.25, 10))
packer.add_bin(Bin('large-envelope', 15.0, 12.0, 0.75, 15))
packer.add_bin(Bin('small-box', 8.625, 5.375, 1.625, 70.0))
packer.add_bin(Bin('medium-box', 11.0, 8.5, 5.5, 70.0))
packer.add_bin(Bin('medium-2-box', 13.625, 11.875, 3.375, 70.0))
packer.add_bin(Bin('large-box', 12.0, 12.0, 5.5, 70.0))
packer.add_bin(Bin('large-2-box', 23.6875, 11.75, 3.0, 70.0))

packer.add_item(Item('50g [powder 1]', 3.9370, 1.9685, 1.9685, 1))
packer.add_item(Item('50g [powder 2]', 3.9370, 1.9685, 1.9685, 2))
packer.add_item(Item('50g [powder 3]', 3.9370, 1.9685, 1.9685, 3))
packer.add_item(Item('250g [powder 4]', 7.8740, 3.9370, 1.9685, 4))
packer.add_item(Item('250g [powder 5]', 7.8740, 3.9370, 1.9685, 5))
packer.add_item(Item('250g [powder 6]', 7.8740, 3.9370, 1.9685, 6))
packer.add_item(Item('250g [powder 7]', 7.8740, 3.9370, 1.9685, 7))
packer.add_item(Item('250g [powder 8]', 7.8740, 3.9370, 1.9685, 8))
packer.add_item(Item('250g [powder 9]', 7.8740, 3.9370, 1.9685, 9))

packer.pack()

for b in packer.bins:
    print(":::::::::::", b.string())

    print("FITTED ITEMS:")
    for item in b.items:
        print("====> ", item.string())

    print("UNFITTED ITEMS:")
    for item in b.unfitted_items:
        print("====> ", item.string())

    print("***************************************************")
    print("***************************************************")

```

## Known Limitations

- Sizes and weights are rounded to `number_of_decimals`: items up, and bins and `max_weight_on_top` down, so an accepted item always fits. Items that you place with `put_item()` are not rounded. If your sizes have more than 3 decimals and must fit exactly, raise `number_of_decimals` in the first call to `pack()`: rounding changes the `Bin` and `Item` objects.
- To keep the positions of an earlier result, create new `Item` objects before you pack into other bins. Packing the same objects again overwrites the positions in the last bin.
- Items can be placed without support, unless you use `min_support`. With it, fewer items may fit.
- The packing is a fast approximation, not the optimal one. `bigger_first=True` usually fills bins better.

## Latest Stable Version
    py3dbp==1.3.0

## Versioning
- **1.x**
    - Two ways to distribute items (all items in all bins - all items in each bin).
    - Get per bin the fitted and unfitted items.
    - Set the limit of decimals of inputs and outputs.
- **0.x**
    - Try to put all items in the first bin that can fit at least one.

See the [changelog](https://github.com/enzoruiz/3dbinpacking/blob/master/CHANGELOG.md) for details.

## Contributing

See [CONTRIBUTING.md](https://github.com/enzoruiz/3dbinpacking/blob/master/CONTRIBUTING.md).

## Credit

* https://github.com/bom-d-van/binpacking
* https://github.com/gedex/bp3d
* [Optimizing three-dimensional bin packing through simulation](https://github.com/enzoruiz/3dbinpacking/blob/master/erick_dube_507-034.pdf)

## License

[MIT](https://github.com/enzoruiz/3dbinpacking/blob/master/LICENSE)