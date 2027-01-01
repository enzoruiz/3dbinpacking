# py3dbp: 3D bin packing for Python

[![CI](https://github.com/enzoruiz/3dbinpacking/actions/workflows/ci.yml/badge.svg)](https://github.com/enzoruiz/3dbinpacking/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/badge/pypi-v2.3.0-blue)](https://pypi.org/project/py3dbp/)
[![Python versions](https://img.shields.io/pypi/pyversions/py3dbp)](https://pypi.org/project/py3dbp/)

You have some items and some boxes. py3dbp tells you which boxes to use and where to put each item, and shows it to you in 3D.

![A box that is filled step by step, and then turns](https://raw.githubusercontent.com/enzoruiz/3dbinpacking/master/docs/step-by-step.gif)

- **Fewer or cheaper boxes.** It looks for the packing that costs you less.
- **The right boxes to buy.** Give it your past orders, and it tells you which sizes to have.
- **Real rules.** Weight limits, fragile items, items that stay upright, nothing in the air, and items that go together or apart.
- **Real bins.** Shelves, room to walk, and what is already inside.
- **Real routes.** Say where the door of the truck is and where each item goes out, and get the order to load.
- **The weight in its place.** Keep the center of gravity in the middle, respect the limit of each axle, and get boxes of a similar weight.
- **Results you can trust.** Each one is checked before you get it, and you know if it is proved to be the best.
- **Easy to see.** One web page shows where everything goes, also to people who do not use Python.

It works for boxes, pallets, trucks and containers.

> Do you use version 1.x? The API is new in 2.0. Read [how to move to 2.0](https://github.com/enzoruiz/3dbinpacking/blob/master/MIGRATION.md) first.

## Install

```sh
pip install py3dbp
```

It needs Python 3.11 or newer, and no other packages.

## Your first packing

A shop has to send this order, and it has boxes of two sizes:

```python
from pathlib import Path

from py3dbp import UPRIGHT_ROTATIONS, Bin, Item, pack

# name, width, height, depth, weight
shoes = Item("Shoes", 33, 13, 21, 1.2)
book = Item("Book", 24, 4, 17, 0.7)
mug = Item("Mug", 12, 11, 12, 0.4)
bottle = Item("Bottle", 9, 30, 9, 1.4, rotations=UPRIGHT_ROTATIONS)
lamp = Item("Lamp", 20, 38, 20, 2.5, rotations=UPRIGHT_ROTATIONS, stackable=False)

# name, width, height, depth, max_weight
small = Bin("Small box", 40, 30, 30, 15, cost=4)
large = Bin("Large box", 60, 40, 40, 30, cost=9)

result = pack(
    items=[shoes] * 5 + [book] * 8 + [mug] * 6 + [bottle] * 4 + [lamp],
    bins=[small] * 5 + [large] * 5,
    min_support=0.8,
)
```

That is all. Now see what you got:

```python
print(f"{result.bins_used} boxes, with a cost of {result.cost}")

for packed in result.bins:
    print(f"{packed.bin.name}: {packed.volume_usage:.0%} full")
    for placement in packed.placements[:3]:
        x, y, z = placement.position
        print(f"  {placement.item.name} at ({x}, {y}, {z})")
```

```text
2 boxes, with a cost of 13
Small box: 86% full
  Shoes at (0, 0, 0)
  Book at (36, 0, 0)
  Bottle at (0, 0, 21)
Large box: 64% full
  Lamp at (0, 0, 0)
  Book at (20, 0, 0)
  Shoes at (27, 0, 0)
```

A position is how far the item is from the left (`x`), from the floor (`y`) and from the back (`z`) of the box.

Use any unit for the sizes, such as centimeters or inches, but always the same one. The same goes for the weights.

## See it in 3D

Numbers are hard to imagine, so make a page and open it in your browser:

```python
Path("result.html").write_text(result.to_html())
```

![The page: the boxes on the left, one of them in 3D, and its items on the right](https://raw.githubusercontent.com/enzoruiz/3dbinpacking/master/docs/page.png)

It is a single file that works without internet and without Python. **Send it to the person who fills the boxes.**

| What you want | How |
| --- | --- |
| Turn the box | Drag with the mouse or one finger |
| Zoom | Use the wheel or two fingers |
| Follow the packing | Move **Step by step**: the items appear one by one, from the bottom up. With a door, in the order to load them |
| See each stop | With stops, each one has its color. Hide a stop to see the truck after it. **Color by kind** shows what each item is |
| Find an item | Click it, in the box or in the list. You can also search it by name |
| See behind | Hide some kinds of items, or choose **See through** |

Click an item and the others become transparent, so you can find it in the middle of a full box:

![One item in its color, and the others transparent](https://raw.githubusercontent.com/enzoruiz/3dbinpacking/master/docs/find-item.png)

The buttons **Front**, **Side** and **Top** show the box as on a plan:

![The box from above](https://raw.githubusercontent.com/enzoruiz/3dbinpacking/master/docs/from-the-top.png)

For a page with only one box, use `result.bins[0].to_html()`. If you need an image for a document, `result.bins[0].plot()` draws one with matplotlib: install it with `pip install "py3dbp[plot]"`. It shows the door and the stops too.

## How do I...?

The next examples use the items and the boxes of the first one.

### Keep the items from floating

`min_support` is the part of its base that each item needs to have on the floor or on other items. With `0.8`, it is 80%. Without it, items can float.

```python
pack([shoes] * 5, [large], min_support=0.8)
```

### Protect fragile items

```python
Item("Lamp", 20, 38, 20, stackable=False)  # nothing above it
Item("Glasses", 20, 10, 20, max_weight_on_top=2)  # it holds up to 2, with all the stack
```

Use them together with `min_support`: an item that floats puts no weight on the others.

### Say what goes on top of what

`only_on_top` has the groups that can be above an item, and `max_stack` says how many items with the same name can be in a stack.

```python
glass = Item("Glasses", 30, 20, 30, group="glass", only_on_top=["glass"])
tools = Item("Tools", 30, 20, 30, group="tools")
water = Item("Water", 40, 30, 30, 18, max_stack=4)

result = pack([glass, glass, tools], [Bin("Box", 30, 60, 30)])
for placement in sorted(result.bins[0].placements, key=lambda p: p.position[1]):
    print(placement.item.name)
```

```text
Tools
Glasses
Glasses
```

- An item without a group cannot go above one with `only_on_top`. What is under that one can be anything.
- Above counts also with air in between, or with other items in between. A shelf ends it: what is over the shelf is not above what is under it.
- If the items of a stack have different limits, the lowest one counts.
- What is fixed in the bin follows these rules too.
- With these rules the items are placed one by one, so a large order can take longer.

### Leave free room around an item

Some items need air, padding, or room for the hands of who loads them. Say how much with `gap`, in the same unit as the sizes:

```python
battery = Item("Battery", 30, 20, 20, 12, gap=2)

result = pack([battery, battery], [Bin("Box", 34, 20, 46)])
for placement in result.bins[0].placements:
    print(*placement.position)
```

```text
2 0 2
2 0 24
```

- The gap is on the four sides, whatever way the item is turned. There is none above or below, so the items can go in a stack.
- Between two items side by side the larger of their gaps counts: they are not added up. One of the two directions is enough, width or depth.
- It is also the distance to the walls, to the side of the door and to the `blocked` parts.
- A new item also respects the gap of what is `fixed`. But what is fixed can be as close to the rest as it already is.
- It counts only for the final place, not for the way to the door.
- The gaps are not part of `used_volume`, `volume_usage` or `used_size`.
- `result.is_optimal` is `True` less often, because what is proved about the volume and the cost does not count the gaps.

### Pack around what is already in the bin

Say what is inside and where. It can be a load from before, a fridge that has to stay by the door, or a column. `pack()` does not move it, and puts the rest around it.

```python
from py3dbp import Placement

fridge = Item("Fridge", 60, 180, 60, 70)
truck = Bin("Truck", 240, 240, 600, 3000, fixed=[Placement(fridge, (0, 0, 0))])

result = pack([shoes] * 5, [truck])
print(len(result.bins[0].placements), "new,", len(result.bins[0].bin.fixed), "fixed")
```

```text
5 new, 1 fixed
```

The position is the lowest corner of the item: width, height and depth. The other items can go on top of it, and its weight counts. If two fixed items overlap, or one is out of the bin, you get a `ValueError` that says which one.

A bin is used only if something new goes in it. To fill a half loaded truck first, give it `cost=0`.

### Add shelves, or keep a part empty

```python
from py3dbp import Shelf, Space

shelf = Shelf(height=120, thickness=3, max_weight=500)
aisle = Space((90, 0, 0), (60, 240, 600))  # room to walk
container = Bin("Container", 240, 240, 600, shelves=[shelf], blocked=[aisle])

result = pack([shoes] * 100, [container])
print(result.is_complete)
```

```text
True
```

The page shows what was already in the bin in gray, the shelves, and in red what stays empty:

![A van with a fridge inside, a shelf and room to walk](https://raw.githubusercontent.com/enzoruiz/3dbinpacking/master/docs/van.png)

- A `Shelf` covers the whole width and depth. Its `height` is from the floor to its lower side. The walls hold it, so fragile items can go under it. `max_weight` limits what is on it.
- A blocked `Space` has a position and a size, and nothing goes in it. It does not hold anything either. For something solid that can hold items, such as a wheel arch, use `fixed`.

### Keep items together or apart

Give the items a `group`, and tell `pack()` the rules.

```python
milk = Item("Milk", 10, 25, 10, group="food")
soap = Item("Soap", 10, 20, 10, group="cleaning")
leg = Item("Table leg", 5, 28, 5, group="table")

result = pack(
    [milk, soap] + [leg] * 4,
    [small] * 3,
    apart=[("food", "cleaning")],  # never in the same box
    together=["table"],  # all in the same box
)
print(result.bins_used)
```

```text
2
```

- For fragile things that need a box each, put the group apart from itself: `apart=[("glass", "glass")]`.
- If the items of a `together` group do not fit in one box, all of them are left out. A part of a table is of no use.

### Load a truck with several stops

Say where the door is, and at which stop each item goes out: 1 is the first place where the truck stops.

```python
from py3dbp import Door

van = Bin("Van", 100, 120, 200, 800, door=Door.FRONT)
desk = Item("Desk", 100, 70, 100, 40, stop=2, rotations=UPRIGHT_ROTATIONS)
washer = Item("Washer", 60, 85, 60, 70, stop=1, rotations=UPRIGHT_ROTATIONS)
chair = Item("Chair", 45, 50, 45, 6, stop=1, rotations=UPRIGHT_ROTATIONS)

result = pack([chair, washer, desk, chair], [van], min_support=0.8)
for number, placement in enumerate(result.bins[0].placements, 1):
    x, y, z = placement.position
    item = placement.item
    print(f"{number}. {item.name} of stop {item.stop} at ({x}, {y}, {z})")
```

```text
1. Desk of stop 2 at (0, 0, 0)
2. Chair of stop 1 at (0, 70, 0)
3. Chair of stop 1 at (45, 70, 0)
4. Washer of stop 1 at (0, 0, 100)
```

The page shows the door, and each stop with its color. The list goes in the order to load, so the last stop is the first one. This is a larger truck, with three stops:

![A truck with its door and the items of three stops, each stop in its color](https://raw.githubusercontent.com/enzoruiz/3dbinpacking/master/docs/truck.png)

- `placements` is the order to load. Each item has a free way to its place, and what it rests on is already in.
- The same order from the end to the start is the order to unload. At each stop, its items go out one by one, and you do not move any other.
- `Door.FRONT` is the side at the `depth`, like the door of a truck. `Door.LEFT` is the side at `x = 0`, and `Door.RIGHT` is the side at the `width`. The door is the whole side.
- All the items have a stop, or none of them has one. If you forget one, you get a `ValueError`. Without stops, a bin with a door still gives you a good order to load.
- What is `fixed` in the bin stays there for the whole route, so it has no stop, and nothing new goes right behind it. An item can go through a `blocked` part, but it does not stay there.
- Fewer items can fit, because each one needs its way. And `result.is_optimal` is `True` less often: with a door it is harder to prove.

### Give each box a similar weight

When an order needs several boxes, the first ones are full and the last one takes what is left, so one can weigh much more than another. With `even_weight`, the weights are as alike as `pack()` can make them:

```python
order = [bottle] * 14 + [book] * 20
for even in (False, True):
    result = pack(order, [small] * 5, min_support=0.8, even_weight=even)
    print([float(packed.total_weight) for packed in result.bins])
```

```text
[14.7, 11.2, 7.7]
[11.2, 11.2, 11.2]
```

The boxes, their cost and the items inside all of them are the same as without it. It does not prove that no other way is more even: `result.is_optimal` is only about the volume and the cost.

### Keep the weight in the middle

A truck with all its weight on one side is hard to drive. Say where its center of gravity can be, as a part of each side: `0.5` is the middle.

```python
from py3dbp import Balance

safe = Bin(
    "Truck", 240, 240, 600, balance=Balance(width=(0.45, 0.55), depth=(0.4, 0.6))
)
engine = Item("Engine", 80, 90, 100, 450, rotations=UPRIGHT_ROTATIONS)

packed = pack([engine] * 3 + [shoes] * 40, [safe], min_support=0.8).bins[0]
x, y, z = packed.center_of_gravity
print(f"{x / 240:.0%} of the width, {z / 600:.0%} of the depth")
```

```text
46% of the width, 40% of the depth
```

- `center_of_gravity` is there for every bin, also without limits. It is from the same corner as the positions, and it counts what is `fixed`. The library takes the weight of each item in its middle.
- The limits are for the bin when it is full and leaves. For a route with stops, use the axles. `pack()` moves the load to follow them, so it can leave free room next to the walls. Fill that room, so that nothing slides.
- If the limits do not let an item in, it goes to another bin or stays out, and its reason can be `Reason.BALANCE`.
- Do not make the limits narrower than you need: with room to choose, more items fit. And `result.is_optimal` is `True` less often, because it is harder to prove.

### Respect the weight on each axle

A truck can be under its total weight and still have too much on one axle. Give its two axles, and `pack()` keeps each one under its limit:

```python
from py3dbp import Axle

legal = Bin(
    "Truck",
    240,
    240,
    600,
    axles=[
        Axle(-100, 7100, empty_load=4300),  # position, max_load
        Axle(420, 11500, empty_load=3200),
    ],
)
packed = pack([engine] * 12, [legal], min_support=0.8).bins[0]
print([round(load) for load in packed.axle_loads])
```

```text
[5546, 7354]
```

`to_html()` shows the load of each axle, the center of gravity and where it can be, and `plot()` draws the center too:

![A truck with its door, the line of an axle, and the center of gravity over the items](https://raw.githubusercontent.com/enzoruiz/3dbinpacking/master/docs/axles.png)

- `position` is how far the axle is from the back wall of the bin (`z = 0`). With `Door.FRONT` that wall is the one behind the driver, so the front axle has a position under 0.
- `empty_load` is what the axle holds when the truck is empty, and `max_load` is its limit with everything. `axle_loads` counts both.
- A group of axles is one axle, at its middle. In a trailer, the first "axle" is the kingpin, where it rests on the tractor.
- When the items have stops, the limits hold also after each stop. It matters: with the back of the truck empty, the front axle can hold more than before.
- An axle never holds less than 0: the truck would lift it.
- The library takes the weight of each item in its middle, and the numbers are as good as the ones that you give. It does not replace a scale.

### Choose the boxes of an item

Frozen food needs the cold truck. Give the names of the boxes where the item can go:

```python
Item("Ice cream", 10, 10, 10, only_in=["Cold truck"])
```

### Choose how an item can turn

By default, it can turn in every direction.

```python
from py3dbp import Rotation

Item("Bottle", 9, 30, 9, rotations=UPRIGHT_ROTATIONS)  # its height stays vertical
Item("Sign", 60, 40, 2, rotations=Rotation.WHD)  # it does not turn
```

### Use the cheapest boxes

Give each box its `cost`. Without it, every box costs 1, so the result has the fewest boxes.

```python
cheap = Bin("Cheap", 40, 30, 30, cost=4)
expensive = Bin("Expensive", 60, 40, 40, cost=9)

result = pack([shoes] * 6, [cheap] * 9 + [expensive] * 9)
print([packed.bin.name for packed in result.bins], result.cost)
```

```text
['Expensive'] 9
```

Each box in the list can be used once, so `[cheap] * 9` means that you have nine.

### Know which boxes to buy

You can buy many sizes of box, but you want to have only a few. Give `choose_bins()` your past orders, the boxes that you could buy, and how many sizes you want at most:

```python
from py3dbp import choose_bins

past_orders = [[mug]] * 6 + [[book] * 2] * 5 + [[shoes]] * 4 + [[shoes, mug, book]] * 2
supplier = [
    Bin("Cube", 15, 15, 15, cost=2),
    Bin("Flat", 30, 10, 20, cost=3),
    Bin("Long", 35, 15, 25, cost=4),
    Bin("Tall", 35, 30, 25, cost=6),
]

choice = choose_bins(past_orders, supplier, sizes=2)
print("Total cost:", choice.cost)
for box, times in choice.uses.items():
    print(f"{box.name}: {times} used")
```

```text
Total cost: 64
Cube: 6 used
Long: 13 used
```

**The `cost` has to be the real price of each box.** If the price of sending it depends on the size, add it too. With the same cost for all of them, the largest box always looks like the best one.

Give each order as many times as you sent it. There are as many boxes of each chosen size as needed, and an order can use several.

Is it worth having one more size? Compare:

```python
for sizes in (1, 2, 3):
    option = choose_bins(past_orders, supplier, sizes)
    print(sizes, [box.name for box in option.bins], option.cost)
```

```text
1 ['Long'] 76
2 ['Cube', 'Long'] 64
3 ['Cube', 'Flat', 'Long'] 59
```

To know what the boxes that you have today cost, give only those, and let it use all of them:

```python
today = [supplier[0], supplier[3]]
print(choose_bins(past_orders, today, sizes=len(today)).cost)
```

```text
78
```

If your boxes are made to measure, create the sizes with a loop. Put your own price in `cost`:

```python
made_to_measure = [
    Bin(f"{width}x{height}x25", width, height, 25, cost=1 + width * height / 200)
    for width in (15, 25, 35)
    for height in (10, 15, 20)
]
print([box.name for box in choose_bins(past_orders, made_to_measure, sizes=2).bins])
```

```text
['15x20x25', '35x15x25']
```

- `choice.results` has the packing of each order, the same as `pack()` gives.
- `choice.incomplete` has the positions of the orders that do not fit in the chosen boxes. Their cost is not in `choice.cost`, so look at it before you compare two costs.
- `choice.is_optimal` is `True` if it is proved that no other choice is better: none completes more orders, or as many for less.
- `min_support`, `apart`, `together` and `time_limit` work as in `pack()`.

With 200 orders and 20 boxes to choose from, it takes about 10 seconds.

### Fill one box as much as possible

```python
from py3dbp import Goal

result = pack([mug] * 50, [small], goal=Goal.FILL_BIN)
print(f"{len(result.bins[0].placements)} mugs in, {len(result.unplaced)} out")
```

```text
12 mugs in, 38 out
```

If you give it several boxes, it uses only the one where the most volume fits.

### Say what goes in first

When not everything fits, `priority` says what matters most. 1 goes first, then 2, and so on. The items without a priority go after all the others.

```python
medicine = Item("Medicine", 20, 20, 30, priority=1)
food = Item("Food", 40, 30, 30, priority=2)
toys = Item("Toys", 40, 40, 40)

result = pack([toys] * 4 + [food] * 6 + [medicine] * 3, [Bin("Cart", 80, 60, 80)])
print([item.name for item in result.unplaced])
```

```text
['Toys', 'Toys', 'Toys']
```

- It is strict: it never leaves out volume of priority 1 to place more of the others. So the boxes can end up less full than without priorities.
- An item that matters less can still be in when one that matters more is out, but only in room that the other cannot use.
- The cost comes after all the priorities. Groups, stops and all the other rules are respected as always.
- `result.priority_bounds` has a number for each priority, the most important first. It is the most volume of it that can be placed with what this result places of the ones before.

### Know why an item has no place

```python
sofa = Item("Sofa", 200, 80, 90)
result = pack([sofa] + [mug] * 13, [small])

for item, reason in result.unplaced_reasons.items():
    print(f"{item.name}: {reason.value}")
```

```text
Sofa: it does not fit in any bin, even alone
Mug: no room was found for it
```

The last one says only that no room was found. With `result.is_optimal`, you know that no other packing is better.

### Look for a better result

`pack()` usually answers in less than half a second. With `time_limit`, it uses up to that many seconds to find something better, or to prove that there is nothing better.

```python
result = pack([shoes] * 5 + [book] * 8, [small] * 5, time_limit=2)
```

### Know how much of the box you need

`used_size` is the width, the height and the depth of the smallest box with all the items inside. Use it to cut a box to its real height, or to pay only for the part of the truck that you use:

```python
width, height, depth = result.bins[0].used_size
print(f"You can cut the box at {height} of {small.height}")
```

```text
You can cut the box at 29 of 30
```

`used_size` only measures the result: `pack()` looks for the volume and the cost.

### See the empty spaces

```python
space = result.bins[0].empty_spaces()[0]  # the largest one
print(space.position, space.size)
```

The spaces can overlap, so do not add up their volumes. An item fits if it fits in one of them, but that is for items without a `gap`: the spaces do not leave out the gaps.

### Save the result as JSON

```python
import json

text = json.dumps(result.to_dict())
```

## What is in the result

| | |
| --- | --- |
| `result.bins` | The boxes that are used. Each one has its `bin`, `placements`, `volume_usage`, `used_volume`, `used_size`, `total_weight`, `center_of_gravity` and `axle_loads`. The last six count what was already in it |
| `result.unplaced` | The items without a place |
| `result.unplaced_reasons` | Why each of them has no place |
| `result.is_complete` | `True` if every item has a place |
| `result.bins_used`, `result.cost`, `result.placed_volume` | The totals |
| `result.is_optimal` | `True` if it is proved that nothing is better |

Each of the `placements` has the `item`, its `position`, its `size` after turning it (width, height and depth), and its `rotation`.

`choose_bins()` gives you a `BinChoice`:

| | |
| --- | --- |
| `choice.bins` | The chosen sizes |
| `choice.cost` | What the complete orders cost with them |
| `choice.uses` | How many boxes of each size the complete orders need |
| `choice.results` | One result for each order, in the same order, as in the table above |
| `choice.incomplete` | The positions of the orders with some item without a place. The first order is 0 |
| `choice.is_optimal` | `True` if it is proved that no other choice is better |

Both have `check()` and `to_dict()`.

The numbers are `Decimal`, because nothing is rounded: `0.1` is exactly one tenth. Use `float()` to mix them with floats.

## Can I trust the result?

**It is correct.** A separate check goes over every result before you get it: nothing overlaps, everything is inside, all the limits are respected, and no item is lost. If it ever found a mistake, you would get a `PackingError` and not a wrong result. You can run it again with `result.check()`, which gives a list of problems: empty if all is right.

**Is it the best one?** `result.is_optimal` answers it:

- `True`: it is proved that no other packing places more volume, or places the same for less cost. With priorities, the volume of each one counts in order.
- `False`: it is not proved. It can still be the best one, and with many items it is often not possible to know.

Without a proof, you still know how much better it could be. No packing places more than `result.volume_bound`, and none that places the same costs less than `result.cost_bound`. If your cost is 5 and the bound is 4, you can save 1 at most.

See [the benchmarks](https://github.com/enzoruiz/3dbinpacking/blob/master/benchmarks/README.md) for how full it gets the boxes, and how fast.

## What it does not do

- It does not choose the height of the shelves: you give it.
- The limits of `balance` and `axles` are only limits: it does not look for the best balance. `is_optimal` is `True` less often with them.
- It does not find the best route: you give the stops. Without a `door`, the order of the steps does not consider the way out.
- With a door, an item moves in a straight line and does not turn on the way. It does not count the room for the person or the forklift: use `blocked` for that.
- With `time_limit`, the result depends on how fast your computer is, and a very short one can give a worse result than no limit. The first answer always finishes, even if it needs more time.

## More

- [Example](https://github.com/enzoruiz/3dbinpacking/blob/master/example.py): the order of the shop, ready to run
- [Changelog](https://github.com/enzoruiz/3dbinpacking/blob/master/CHANGELOG.md)
- [How to move from 1.x](https://github.com/enzoruiz/3dbinpacking/blob/master/MIGRATION.md)
- [Contributing](https://github.com/enzoruiz/3dbinpacking/blob/master/CONTRIBUTING.md)
- [Benchmarks](https://github.com/enzoruiz/3dbinpacking/blob/master/benchmarks/README.md)

## Credit

Version 1.x, where this library started, was based on [binpacking](https://github.com/bom-d-van/binpacking), [bp3d](https://github.com/gedex/bp3d) and [Optimizing three-dimensional bin packing through simulation](https://github.com/enzoruiz/3dbinpacking/blob/master/erick_dube_507-034.pdf).

## License

[MIT](https://github.com/enzoruiz/3dbinpacking/blob/master/LICENSE)
