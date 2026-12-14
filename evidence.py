"""Immutable public evidence shared by every alternative in a decision."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Effect:
    key: int
    acquired: int | None
    expires: int | None  # First turn without the effect


@dataclass(frozen=True)
class Evidence:
    turn: int = 0
    depth: int = 4
    effects: tuple[Effect, ...] = ()

    shelves: tuple = ()  # active rules, public pattern, final shelf, count
    proposals: tuple = ()  # observed replacements of this proposal on this turn
    transitions: tuple = ()  # turn entering, before, after, count
    stacking_confirmed: bool = False
    timing: tuple = ()  # speed, target, number of attempts, chance of success
    income: float | None = None
    bottle_price: int | None = None
    rule_price: int | None = None

    @classmethod
    def for_position(cls, b, effects):
        # Choose once, before comparing plays. Slower races get more deals.
        gap = b.femme[1]-b.femme[0] + (10 if 14 in b.rules else 0)
        depth = min(24, max(6, (gap+1)//2 + 3))
        return cls(b.turn, depth, effects)

    def remaining(self, key, offset=0):
        return sorted((None if e.expires is None else max(0, e.expires-self.turn-offset)
                       for e in self.effects if e.key == key),
                      key=lambda n: n if n is not None else -1)

    def modifiers(self):
        # Missing protection is worst for a drink, but active protection
        # can reduce a Kiss transfer or trigger Femme's Blessing.
        values = {0}
        for e in self.effects:
            delta = e.key-200 if e.key > 200 else 100-e.key
            if e.expires is None:
                values |= {v+delta for v in values}
            elif e.expires > self.turn:
                values = {v+delta for v in values}
        return tuple(sorted(values))

    def modifier(self):
        # Assume unknown penalties persist and unknown protection is absent.
        return sum(e.key-200 if e.key > 200 else 100-e.key if e.expires is not None else 0
                   for e in self.effects if e.expires is None or e.expires > self.turn)

    def chance(self, speed, target):
        return next(((n,p) for s,t,n,p in self.timing if (s,t) == (speed,target)), (0,.5))

    def samples(self, rules, pattern):
        for key in (pattern, None):
            rows = tuple((pool, weight) for active, count, pool, weight in self.shelves
                         if active == rules and count == key and weight > 0)
            if rows:
                return rows
        return ()

    def changes(self, rules):
        return any(before == rules and after != rules and self.turn < at <= self.turn+self.depth
                   for at,before,after,_ in self.transitions)

    def next_rules(self, turn, rules, roll):
        changes = [(after, weight) for at, before, after, weight in self.transitions
                   if at == turn and before == rules]
        return choose(changes, roll) if changes else rules


def choose(entries, roll):
    point = roll * sum(weight for _, weight in entries)
    for value, weight in entries:
        point -= weight
        if point < 0:
            return value
    return entries[-1][0]
