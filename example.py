from py3dbp import Bin, Item, pack

bins = [
    Bin("small-envelope", 11.5, 6.125, 0.25, 10),
    Bin("large-envelope", 15.0, 12.0, 0.75, 15),
    Bin("small-box", 8.625, 5.375, 1.625, 70.0),
    Bin("medium-box", 11.0, 8.5, 5.5, 70.0),
    Bin("medium-2-box", 13.625, 11.875, 3.375, 70.0),
    Bin("large-box", 12.0, 12.0, 5.5, 70.0),
    Bin("large-2-box", 23.6875, 11.75, 3.0, 70.0),
]

items = [
    Item("50g [powder 1]", 3.9370, 1.9685, 1.9685, 1),
    Item("50g [powder 2]", 3.9370, 1.9685, 1.9685, 2),
    Item("50g [powder 3]", 3.9370, 1.9685, 1.9685, 3),
    Item("250g [powder 4]", 7.8740, 3.9370, 1.9685, 4),
    Item("250g [powder 5]", 7.8740, 3.9370, 1.9685, 5),
    Item("250g [powder 6]", 7.8740, 3.9370, 1.9685, 6),
    Item("250g [powder 7]", 7.8740, 3.9370, 1.9685, 7),
    Item("250g [powder 8]", 7.8740, 3.9370, 1.9685, 8),
    Item("250g [powder 9]", 7.8740, 3.9370, 1.9685, 9),
]

result = pack(items, bins)

print(f"Bins used: {result.bins_used}")
print(f"Proved to be the best result: {'yes' if result.is_optimal else 'no'}")

for packed in result.bins:
    print()
    print(
        f"{packed.bin.name}: {packed.volume_usage:.0%} full, "
        f"weight {packed.total_weight}"
    )
    for placement in packed.placements:
        position = ", ".join(str(value) for value in placement.position)
        size = " x ".join(str(value) for value in placement.size)
        print(f"  {placement.item.name:<16} at ({position}), size {size}")

if result.unplaced:
    print()
    print("Without a place:")
    for item in result.unplaced:
        print(f"  {item.name}")
