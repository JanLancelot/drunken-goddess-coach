"""Exhaustive one-turn examples for the normal rules in winning-lines.md.

Policies receive only the information available after their stated reveals.
Both the shuffle and Femme's choice are treated as adversarial. No memory reads.
"""
from itertools import permutations
from typing import NamedTuple


class Play(NamedTuple):
    mode: str
    slot: int  # The glass left for Femme in Double-Fist, the selected one otherwise
    blessings: tuple = ()  # (slot, factor) pairs, applied before the final play


def outcomes(row, play):
    values = list(row)
    for pos, multiplier in play.blessings:
        values[pos] = max(-99, min(99, values[pos] * multiplier))
    chosen = values.pop(play.slot)
    if play.mode == "double":
        # Level 1. No favorable halving needed.
        yield sum(values), chosen
    elif play.mode == "bell_max":
        yield chosen, sum(values)
    else:
        for other in values:
            if play.mode == "kiss":
                yield 0, max(0, chosen) + other
            elif play.mode == "drink":
                yield chosen, other
            elif play.mode == "smash":
                yield 0, other
            else:
                raise ValueError(play.mode)


def verify(title, pool, reveals, decide, expected):
    # With two reveals the third value follows by subtraction from the shelf.
    results = []
    for row in set(permutations(pool)):
        visible = row if reveals == 2 else row[:reveals]
        play = decide(*visible)
        results.extend(outcomes(row, play))
    worst = max(y for y, _ in results), min(f for _, f in results)
    if worst != expected:
        raise AssertionError((title, worst, expected, results))
    print(f"{title:36} {len(results):2} branches    you <= {worst[0]:2}    Femme >= {worst[1]:2}")


def main():
    weak, strong = (1, 1, 5), (1, 5, 5)
    verify("Blind Kiss", strong, 0, lambda: Play("kiss", 0), (0, 6))
    # The reveal in the next two cases is from Blessing itself. Its displayed
    # result is twice the original value supplied to the decision.
    verify("Blind Bless + Kiss", strong, 1,
           lambda x: Play("kiss", 0 if x == 5 else 1, ((0, 2),)), (0, 7))
    verify("Blind Bless + optional Double", strong, 1,
           lambda x: Play("double" if x == 5 else "drink", 0, ((0, 2),)), (6, 5))
    verify("Check + optional Double", strong, 1,
           lambda x: Play("double" if x == 5 else "drink", 0), (6, 5))
    verify("Check + Bless + Kiss", strong, 1,
           lambda x: bless_kiss(0 if x == 5 else 1, 2), (0, 11))
    verify("Check + Bless + forced 10", strong, 1,
           lambda x: Play("double", 0 if x == 5 else 1, ((0 if x == 5 else 1, 2),)), (6, 10))
    verify("Known 5 + Double", weak, 2,
           lambda *row: Play("double", row.index(5)), (2, 5))
    for factors, floor in [((2,), 10), ((2, 2), 20), ((5, 5), 99)]:
        verify(f"Known 5 + {factors} + Double", weak, 2,
               lambda *row: Play("double", row.index(5),
                                 tuple((row.index(5), m) for m in factors)), (2, floor))
    verify("Known 1 + Breakthrough", strong, 2,
           lambda *row: Play("smash", row.index(1)), (0, 5))
    verify("Known 1 + Bell MAX", strong, 2,
           lambda *row: Play("bell_max", row.index(1)), (1, 10))
    verify("Known 1 + Bless + Bell MAX", strong, 2,
           lambda *row: Play("bell_max", row.index(1), ((row.index(5), 2),)), (1, 15))
    verify("Triple 5 + Breakthrough", (5, 5, 5), 0, lambda: Play("smash", 0), (0, 5))
    verify("Triple 5 + Kiss", (5, 5, 5), 0, lambda: Play("kiss", 0), (0, 10))
    verify("Known 9 + Bless + Double", (1, 1, 9), 2,
           lambda *row: Play("double", row.index(9), ((row.index(9), 2),)), (2, 18))
    verify("Bless Water", (-3, 5, 5), 2,
           lambda *row: Play("drink", row.index(-3), ((row.index(-3), 2),)), (-6, 5))
    # One counterexample rules out a guaranteed victory from every position.
    if not all(19 + y >= 20 and f < 20 for i in range(3)
               for y, f in outcomes((1, 1, 1), Play("drink", i))):
        raise AssertionError("Unexpected escape from a forced loss")


def bless_kiss(slot, factor):
    return Play("kiss", slot, ((slot, factor),))


if __name__ == "__main__":
    main()
