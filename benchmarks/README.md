# Benchmarks

How full the bins get, how many are used and how long it takes. Each result goes through the independent check: there was no invalid one, in 2.0 or in 1.4.1.

## Run them

```sh
python benchmarks/run.py                           # all the groups, 20 cases of each
python benchmarks/run.py cut-50 thpack9 --cases 5  # only some of them
python benchmarks/run.py --time-limit 10           # with more time for each case
```

To measure 1.x, install it in another folder:

```sh
pip install --target old py3dbp==1.4.1
python benchmarks/run.py --old old
```

## The cases

- **cut-N**: a bin cut at random into N items, so the best result is always one full bin. It is hard to find: the items fit in only a few ways. `cut-50-support` also uses `min_support=0.8`.
- **ship-N**: N different items with a weight, and three kinds of bins, each with its cost and its weight limit.
- **fragile-N**: N different items, more than fit in one bin, with `min_support=0.8`, some items with `stackable=False` and most with `max_weight_on_top`.
- **thpack1 to thpack8**: known cases from [OR-Library](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/thpackinfo.html), with one container and more items than fit. The best possible fill is not known.
- **thpack9**: known cases with many equal containers. The goal is to use the fewest.

The first run downloads the known cases to `benchmarks/data`. Some lines of thpack9 have a number missing, and `cases.py` adds it.

## 2.0 and 1.4.1

2.1, 2.2 and 2.3 are not in the tables, because they give the same results as 2.0 in these cases, in about the same time. What is new in them is only used if you ask for it.

Up to 50 cases of each group. cut-1000 is not here, because 1.4.1 needs too long for it. 1.4.1 uses `bigger_first=True, distribute_items=True`, its best options.

- **Fullest bin**: how full the fullest bin is, on average. Higher is better.
- **Cost**: the total cost of the used bins, on average. It is the number of bins, except in the ship groups. Lower is better.
- **Proved**: how many results are proved to be the best one.

| Group | Fullest bin, 1.4.1 | 2.0 | Cost, 1.4.1 | 2.0 | Mean time, 1.4.1 | 2.0 | Proved in 2.0 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| cut-10 | 76.0% | 100.0% | 2.00 | 1.00 | 0.00 s | 0.02 s | 50 of 50 |
| cut-20 | 73.1% | 83.4% | 2.00 | 1.96 | 0.00 s | 0.14 s | 2 of 50 |
| cut-50 | 75.1% | 83.2% | 2.00 | 2.00 | 0.04 s | 0.13 s | 0 of 50 |
| cut-100 | 77.7% | 85.2% | 2.00 | 2.00 | 0.24 s | 0.22 s | 0 of 50 |
| cut-200 | 79.7% | 87.6% | 2.00 | 2.00 | 1.53 s | 0.25 s | 0 of 50 |
| cut-400 | 82.0% | 89.5% | 2.00 | 2.00 | 14.66 s | 0.23 s | 0 of 50 |
| cut-50-support | 65.5% | 77.0% | 2.00 | 2.00 | 0.04 s | 0.17 s | 0 of 50 |
| fragile-200 | 62.4% | 73.1% | 1.00 | 1.00 | 0.46 s | 0.39 s | 0 of 50 |
| fragile-400 | 64.9% | 77.4% | 1.00 | 1.00 | 0.66 s | 0.40 s | 0 of 50 |
| ship-20 | 71.3% | 78.5% | 22.12 | 15.28 | 0.00 s | 0.10 s | 23 of 50 |
| ship-80 | 91.4% | 94.4% | 57.12 | 50.76 | 0.07 s | 0.16 s | 0 of 50 |
| thpack1 | 81.9% | 93.1% | 1.00 | 1.00 | 0.99 s | 0.08 s | 0 of 50 |
| thpack2 | 81.4% | 93.9% | 1.00 | 1.00 | 0.57 s | 0.09 s | 0 of 50 |
| thpack3 | 82.1% | 93.3% | 1.00 | 1.00 | 0.52 s | 0.09 s | 0 of 50 |
| thpack4 | 81.1% | 92.9% | 1.00 | 1.00 | 0.46 s | 0.10 s | 0 of 50 |
| thpack5 | 80.7% | 92.9% | 1.00 | 1.00 | 0.48 s | 0.11 s | 0 of 50 |
| thpack6 | 80.6% | 92.5% | 1.00 | 1.00 | 0.45 s | 0.11 s | 0 of 50 |
| thpack7 | 80.3% | 91.6% | 1.00 | 1.00 | 0.45 s | 0.11 s | 0 of 50 |
| thpack8 | 67.9% | 70.9% | 1.00 | 1.00 | 1.01 s | 0.03 s | 13 of 15 |
| thpack9 | 84.1% | 93.1% | 17.72 | 14.96 | 0.11 s | 0.05 s | 19 of 47 |

What this shows:

- 2.0 fills the bins more and costs less, or the same, on average in every group. In a single case, 1.4.1 can still be better.
- With up to 50 items, and in ship-80, 1.4.1 is faster. 2.0 uses about 0.1 or 0.2 seconds to look for something better.
- In the thpack and fragile groups, and with 100 items or more in the cut groups, 2.0 is faster. The time of 1.4.1 grows quickly with the number of items.
- In ship-80, 2.0 uses a few more bins than 1.4.1 (4.18 and 4.08 on average), because they cost less together.
- With 50 items or more, the perfect cuts still need two bins, and 2.0 does not find the only full one.

## With more time

20 cases of each group, with `time_limit=10`. These are the first 20, so do not compare them with the table above.

| Group | Fullest bin | Cost | Unplaced items | Proved | Mean time |
| --- | --- | --- | --- | --- | --- |
| cut-10 | 100.0% | 1.00 | 0.0 | 20 of 20 | 0.02 s |
| cut-20 | 95.1% | 1.25 | 0.0 | 15 of 20 | 7.18 s |
| cut-50 | 83.2% | 2.00 | 0.0 | 0 of 20 | 10.00 s |
| cut-100 | 85.0% | 2.00 | 0.0 | 0 of 20 | 10.01 s |
| cut-200 | 87.6% | 2.00 | 0.0 | 0 of 20 | 10.02 s |
| cut-400 | 89.7% | 2.00 | 0.0 | 0 of 20 | 10.04 s |
| cut-50-support | 77.0% | 2.00 | 0.0 | 0 of 20 | 10.00 s |
| fragile-200 | 82.0% | 1.00 | 129.2 | 0 of 20 | 10.01 s |
| fragile-400 | 86.5% | 1.00 | 332.7 | 0 of 20 | 10.03 s |
| ship-20 | 82.9% | 15.00 | 0.0 | 15 of 20 | 3.88 s |
| ship-80 | 93.9% | 50.90 | 0.0 | 0 of 20 | 10.01 s |
| thpack1 | 94.3% | 1.00 | 9.9 | 0 of 20 | 10.01 s |
| thpack2 | 95.3% | 1.00 | 6.2 | 0 of 20 | 10.01 s |
| thpack3 | 95.2% | 1.00 | 7.2 | 0 of 20 | 10.01 s |
| thpack4 | 94.8% | 1.00 | 7.8 | 0 of 20 | 10.01 s |
| thpack5 | 94.6% | 1.00 | 7.5 | 0 of 20 | 10.01 s |
| thpack6 | 94.4% | 1.00 | 7.1 | 0 of 20 | 10.01 s |
| thpack7 | 93.8% | 1.00 | 8.2 | 0 of 20 | 10.01 s |
| thpack8 | 71.0% | 1.00 | 3.5 | 13 of 15 | 1.38 s |
| thpack9 | 94.5% | 20.45 | 0.0 | 10 of 20 | 5.04 s |

More time helps most with few items, where a proof is possible, and when filling one container.

Measured with Python 3.12 on an Intel Core i7-11700F. The first table runs one case at a time, with both versions measured at the same moment. The second one runs six cases at a time.
