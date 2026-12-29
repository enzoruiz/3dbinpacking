"""Pack the order of a shop, print the result, and make a page to see it in 3D."""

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

if __name__ == "__main__":
    print(f"{result.bins_used} boxes, with a cost of {result.cost}")
    for packed in result.bins:
        print(f"\n{packed.bin.name}: {packed.volume_usage:.0%} full")
        for placement in packed.placements:
            position = ", ".join(str(side) for side in placement.position)
            print(f"  {placement.item.name:<7} at ({position})")
    for item in result.unplaced:
        print(f"{item.name} has no place")

    Path("result.html").write_text(result.to_html())
    print("\nOpen result.html in your browser to see it in 3D.")
