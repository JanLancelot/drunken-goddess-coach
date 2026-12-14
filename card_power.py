"""Card levels and effects shared by the turn search, forecast and overlay."""

NAMES = {1: 'Check', 2: 'Double-Fist', 3: 'Cool Off', 4: 'Blessing', 5: 'Bell',
         6: 'Breakthrough', 7: 'Doping', 8: 'Heaven or Hell', 9: 'Pukey Kiss', 10: 'Resetting Shot'}
OVERKILL_MARGIN = 10
OVERKILL_BONUS = 55  # Strategy score for turning a win into an overkill.
THRESHOLDS = {1: 1, 2: 2, 3: 2, 4: 10, 5: 10, 6: 2, 7: 1, 8: 2, 10: 2}

# Index zero is locked. The last entry is MAX.
REVEAL = (0, 0, .30, .60, .90)
HALVE = (0, 0, .10, .25, .50)
BELL = (0, .50, .70, .90, 1)
SMASH_CHECKS = (0, 0, .50, 1, 2)
COIN_SPEED = (0, 100, 50, 25, 10)
RESET_CHECK = (0, 0, .25, .50, 1)


def restricted(rules, cards):
    # A visible trick has no verified price under Trick Tax. With Limit
    # and multiple unsealed types the permitted type is ambiguous.
    return 19 in rules or (12 in rules and len({k for k,_ in cards if k in NAMES}) != 1)


def threshold(key, target, cap, rules=()):
    base = cap-5+target if key == 9 else THRESHOLDS[key]+12*(target-1)
    return base + (20 if 9 in rules else 0)


def level(key, rank, meter, rules=()):
    current, cap = meter
    if 9 in rules:
        current -= 20
    if key == 9:
        return max(0, min(rank, current - cap + 5))
    if key not in THRESHOLDS:
        return 0
    return max(0, min(rank, 1 + (current - THRESHOLDS[key]) // 12))


def cool_effect(meter, level):
    """Return actual relief and permanent limit loss at the playable level."""
    if not level:
        return 0, 0
    return min(meter, 10 if level == 4 else 8), (0,3,2,1,1)[level]


def halved(gain):
    return gain//2 if gain > 0 else gain


def glass_gain(value, modifier):
    """Apply passives separately. Water ignores reductions and can heal."""
    if value < 0:
        return value + max(0, modifier)
    return max(0, value + modifier)


def resolve_drinks(cap, own, gap, femme_cap, drink, transfer, rules):
    """Return the new player limit and Femme's signed gap to her limit.

    A negative gap measures overshoot. Score the glass and Kiss transfer
    separately under Last Call because either hit can trigger a reset.
    """
    if 17 in rules and own <= drink + transfer:
        cap -= 10
    if 13 in rules:
        drink, transfer = -drink, -transfer

    def hit(before, amount):
        after = before - amount
        if -OVERKILL_MARGIN < after <= 0:
            after = 6
        return min(after, femme_cap)

    if 14 not in rules:
        return cap, min(femme_cap, gap - drink - transfer)
    if not transfer:
        return cap, hit(gap, drink)

    def resolve(first, second):
        remaining = hit(gap, first)
        return remaining if remaining <= -OVERKILL_MARGIN else hit(remaining, second)

    # Keep the worse order until the game confirms which resolves first.
    return cap, max(resolve(drink, transfer), resolve(transfer, drink))


def effect(key, lv):
    if not lv:
        return 'locked'
    return {1: f'{REVEAL[lv]:.0%} extra reveal', 2: f'{HALVE[lv]:.0%} half gain',
            3: f'Lv. {lv}', 4: f'×{lv+1}', 5: f'{BELL[lv]:.0%} both glasses',
            6: ('', '0 Checks', '50% Check', '1 Check', '2 Checks')[lv],
            7: f'−{lv} per Liver', 8: f'{COIN_SPEED[lv]}% speed',
            9: f'{lv-1} Checks', 10: f'{RESET_CHECK[lv]:.0%} Check'}[key]
