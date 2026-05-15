from py3dbp import Packer, Bin, Item


SOURCE_FIXTURES = "https://packrift.github.io/packaging-optimization-benchmark-corpus/cartonization-solver-fixtures.html"

PACKRIFT_CARTONS = [
    ("1066", 10, 6, 6),
    ("1684", 16, 8, 4),
    ("20146", 20, 14, 6),
    ("24108", 24, 10, 8),
    ("402020", 40, 20, 20),
]

DEMO_ORDERS = [
    ("demo-small", 7.5, 4.5, 3.5, 1),
    ("demo-flat", 15.0, 7.0, 2.5, 2),
    ("demo-long", 21.0, 8.5, 5.0, 1),
]


def build_packer():
    packer = Packer()

    for sku, length, width, height in PACKRIFT_CARTONS:
        packer.add_bin(Bin(f"Packrift {sku}", length, width, height, 65))

    for order_id, length, width, height, quantity in DEMO_ORDERS:
        for index in range(1, quantity + 1):
            packer.add_item(Item(f"{order_id}-{index}", length, width, height, 1))

    return packer


def main():
    packer = build_packer()
    packer.pack(bigger_first=True, distribute_items=False, number_of_decimals=2)

    print(f"Source fixtures: {SOURCE_FIXTURES}")
    for bin_ in packer.bins:
        fitted = [item.name for item in bin_.items]
        print(f"{bin_.name}: fitted={len(fitted)} unfitted={len(bin_.unfitted_items)}")
        if fitted:
            print(f"  items={', '.join(fitted)}")


if __name__ == "__main__":
    main()
