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

The next release requires Python 3.11 or newer.

## Basic Explanation

Bin and Items have the same creation params:
```
my_bin = Bin(name, width, height, depth, max_weight)
my_item = Item(name, width, height, depth, weight)
```
Packer have three main functions:
```
packer = Packer()           # PACKER DEFINITION

packer.add_bin(my_bin)      # ADDING BINS TO PACKER
packer.add_item(my_item)    # ADDING ITEMS TO PACKER

packer.pack()               # PACKING - by default (bigger_first=False, distribute_items=False, number_of_decimals=3)
```

After packing:
```
packer.bins                 # GET ALL BINS OF PACKER
my_bin.items                # GET ALL FITTED ITEMS IN EACH BIN
my_bin.unfitted_items       # GET ALL UNFITTED ITEMS IN EACH BIN
```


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

- With several bins and `distribute_items=False`, the bins share the same `Item` objects. Which items fit in each bin is correct, but their positions and rotations are only reliable for the last bin in `packer.bins`. Pack one bin at a time with new items if you need positions ([#25](https://github.com/enzoruiz/3dbinpacking/issues/25)).
- Create new `Packer`, `Bin` and `Item` objects for each run. Reusing them keeps old results ([#33](https://github.com/enzoruiz/3dbinpacking/issues/33)).
- Sizes are rounded to `number_of_decimals`, so an item slightly larger than the bin can be accepted.
- Gravity is not considered: items can be placed without support ([#34](https://github.com/enzoruiz/3dbinpacking/issues/34)).
- The packing is a fast approximation, not the optimal one. `bigger_first=True` usually fills bins better.

## Latest Stable Version
    py3dbp==1.1.2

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