"""Bounded simulations from a public position. No process access or live randomness."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations
from math import comb
from random import Random
from typing import NamedTuple

from evidence import Evidence, choose
from planning import active, Interrupted
from card_power import (BELL, COIN_SPEED, HALVE, RESET_CHECK, REVEAL, SMASH_CHECKS,
                        OVERKILL_BONUS, OVERKILL_MARGIN, cool_effect, glass_gain, halved, level, resolve_drinks, threshold, restricted)

DEPTH = 4
DEFAULT_DRAWS = ((1, 1, 70), (2, 1, 20), (3, 1, 10))
DEFAULT_PATTERNS = ((0, 5), (1, 45), (2, 45), (3, 5))
WIN_LIMIT = .10
OVERKILL_WEIGHT = .40
FORECAST_TIE = .02
EPS = 1e-8


def allows_trade(win_loss, extra_overkill, safer=False):
    """Compare against the best win forecast over the same turns."""
    if win_loss < -EPS:
        return True
    if win_loss <= EPS:
        return safer or extra_overkill >= -EPS
    if safer and win_loss <= FORECAST_TIE + EPS and abs(extra_overkill) <= EPS:
        return True
    return win_loss <= WIN_LIMIT + EPS and OVERKILL_WEIGHT * extra_overkill >= win_loss - EPS


def bottle_values(rules):
    """Estimate a fresh shelf only. Visible glasses already include rule effects."""
    scale = (2 if 1 in rules else 1) * (3 if 2 in rules else 1)
    weak, strong = (-3, 9) if 11 in rules else (1, 5)
    if 8 in rules:
        weak = strong
    return weak * scale, strong * scale


@lru_cache(512)
def fresh_shelves(rules, pattern, evidence):
    """Condition special substitutions on rules and pattern. Observed
    shelves are final values, including any multipliers already applied.
    """
    observed = evidence.samples(rules, pattern) if evidence else ()
    if observed:
        return observed
    weak, strong = bottle_values(rules)
    return (((weak,)*(3-pattern) + (strong,)*pattern, 1),)


@dataclass(frozen=True)
class DiscardChoice:
    you: tuple
    femme: tuple
    cards: tuple
    required: int
    selected: tuple = ()
    blocked: int = 0
    selected_blocked: int = 0
    turn: int = 1
    draws: tuple = DEFAULT_DRAWS
    patterns: tuple = ()
    rules: tuple = ()
    evidence: Evidence | None = None


@dataclass(frozen=True)
class DiscardPlan:
    drop: tuple
    keep: tuple
    score: float
    wins: float
    busts: float
    overkills: float


def passive(key):
    if 101 <= key <= 104:
        return 100-key
    if 201 <= key <= 204:
        return key-200
    return 0


@lru_cache(8192)
def card_value(key, rank, meter, cap, near_win, rules):
    """Estimated meter points and combo availability before the limit.

    Each level adds only its marginal effect. Weight a future upgrade by
    distance to its threshold, with half credit at four meter points.
    """
    active = level(key, rank, (meter, cap), rules)
    peak = level(key, rank, (cap-1, cap), rules)
    if not peak:
        return 0, 0
    high = cap-meter <= 6
    if key == 3:
        relief, loss = cool_effect(meter, active)
        now = max(0, relief-loss)
        relief, loss = cool_effect(cap-1, peak)
        later = max(0, relief-loss)
        return (now + .5*(later-now)) * (1 if high else .75), 0

    def power(lv):
        if key == 1:
            return 2.1 + 4/3*REVEAL[lv] + near_win
        if key == 2:
            return (.6 if high else 1.3) + 2*HALVE[lv]
        if key == 4:
            return 2.5*lv
        if key == 5:
            return 4*BELL[lv]
        if key == 6:
            return (5 if high else 2.6) + near_win + SMASH_CHECKS[lv]
        if key == 7:
            return 1.1*lv
        if key == 8:
            return 2.6  # Coin speed changes, modeled odds stay even.
        if key == 9:
            return (5.5 if high else 1.3) + near_win + lv-1
        return 1.4 + 2.1*RESET_CHECK[lv]

    value = power(active) if active else 0
    ready = float(bool(active))
    for lv in range(active+1,peak+1):
        distance = threshold(key,lv,cap,rules)-meter
        credit = 4/(4+distance)
        if lv == 1:
            ready = credit
        value += credit * (power(lv) - (power(lv-1) if lv > 1 else 0))
    return value, ready


@lru_cache(16384)
def reserve(cards, room, need, meter, rules=()):
    """Estimate useful retained power, discounting duplicates and locked pairs."""
    unavailable = restricted(rules, cards)
    counts = Counter(k for k,_ in cards)
    ready: dict[int, float] = defaultdict(float)
    score = 0.0
    for key, rank in cards:
        if passive(key):
            score -= passive(key) * 1.45
            continue
        if unavailable:
            continue
        value, available = card_value(key, rank, meter, meter+room, need <= 5, rules)
        score += value / (1 + .55*(counts[key]-1))
        ready[key] = max(ready[key], available)
    score += ready[1]*(.9*ready[2] + .8*ready[4] + .6*ready[5])
    score += 1.4*ready[4]*max(ready[5],ready[2],ready[9])
    if counts[4] > 1 and need > 5:
        score += 1.5*ready[4]
    if room > 3:
        score += .9*ready[7]*ready[2]
    return score


@lru_cache(8192)
def trim(cards, limit, room, need, meter, rules=()):
    """Keep strong combinations when a projected draw exceeds capacity."""
    while len(cards) > limit:
        cards = max((cards[:i]+cards[i+1:] for i in range(len(cards))
                     if not i or cards[i] != cards[i-1]),
                    key=lambda hand: reserve(hand, room, need, meter, rules))
    return cards


@lru_cache(32768)
def draw_reserve(cards, limit, room, need, meter, draws, count, rules=()):
    """Expected value of the hand kept after seeing the incoming cards."""
    if not count:
        return reserve(trim(cards,limit,room,need,meter,rules),room,need,meter,rules)
    draws = draws or DEFAULT_DRAWS
    return sum(weight * draw_reserve(tuple(sorted(cards+((key,rank),))), limit,
                                     room, need, meter, draws, count-1, rules)
               for key,rank,weight in draws) / sum(weight for _,_,weight in draws)


@lru_cache(128)
def scenarios(draws, patterns, count, depth):
    # Common stratified samples let competing plans face the same future deals.
    rng = Random(1703)
    flips = Random(3081)
    effects = Random(4027)
    deals = Random(6237)
    def column(entries):
        total = sum(w for _,w in entries)
        values = []
        for i in range(count):
            threshold = (i + .5) * total / count
            for value, weight in entries:
                threshold -= weight
                if threshold <= 0:
                    values.append(value)
                    break
        rng.shuffle(values)
        return values
    cards = [((key,rank),w) for key,rank,w in draws]
    steps = []
    for _ in range(depth):
        steps.append(tuple(zip(column(patterns), column(cards), column(cards),
                               (rng.random() for _ in range(count)),
                               (rng.random() for _ in range(count)),
                               (rng.random() for _ in range(count)),
                               (rng.random() for _ in range(count)),
                               (flips.random() for _ in range(count)),
                               (effects.random() for _ in range(count)),
                               (deals.random() for _ in range(count)),
                               (deals.random() for _ in range(count)))))
    return tuple(zip(*steps))


class Projection(NamedTuple):
    score: float
    wins: float
    busts: float
    room: float
    need: float
    overkills: float
    first_finish: float
    first_value: float


def forecast(*args, **kwargs):
    """Retain the original five-value interface for meter projections."""
    return forecast_details(*args, **kwargs)[:5]


def forecast_details(*args, **kwargs):
    return projection(*args, **kwargs)[:6]


def next_turn_value(room, left):
    """Extra preference for an upgrade that delivers on the very next deal."""
    if room <= 0:
        return -16
    if left <= 0:
        return 24 + 14 * (left <= -OVERKILL_MARGIN)
    return min(6, room) - min(12, left)


@lru_cache(65536)
def projection(y, cap, need, cards, limit, draws, patterns, draw_count=1, samples=12,
               first_rules=(), freeze=None, femme_cap=float("inf"), evidence=None, offset=1):
    """Simulate a shared horizon, also measuring the first deal separately.

    A frozen run replays just that deal with a held card capped at its
    earlier level. Both runs trim the same draws and see the same bottles,
    reveals and effect rolls. The frozen result never feeds the displayed odds.
    """
    # Estimate the outcome conditional on active rules remaining
    # in effect. A new proposal causes the panel to replan.
    depth = evidence.depth if evidence else DEPTH
    paths = scenarios(draws or DEFAULT_DRAWS, patterns or DEFAULT_PATTERNS, samples, depth)
    check_rank = next((rank for key,rank,_ in draws if key == 1), 1)
    score = wins = overkills = busts = room_total = need_total = 0.0
    first_value = first_finish = 0
    # A passive has no playable rank. In simulated hands its second field
    # holds its own remaining deals, including the one about to be played.
    timed = []
    seen: Counter[int] = Counter()
    for key, rank in cards:
        if passive(key):
            lives = evidence.remaining(key, offset) if evidence else []
            copy = seen[key]
            seen[key] += 1
            # Additional copies here are earned by Doping on this play.
            life = lives[copy] if copy < len(lives) else 2
            if life is None:
                life = 0 if key < 200 else (evidence.depth if evidence else DEPTH)
            if not life:
                continue
            rank = life
        timed.append((key,rank))
    for path in paths:
        current, maximum, left = y, cap, need
        hand, incoming = tuple(timed), draw_count
        rules = first_rules
        for step, (pattern, draw1, draw2, reveal, bonus, take, other, flip, proc, deal, change) in enumerate(path):
            if evidence and evidence.transitions and step + offset:
                rules = evidence.next_rules(evidence.turn + step + offset, rules, change)
            shelves = fresh_shelves(rules, pattern, evidence)
            pool = shelves[0][0] if len(shelves) == 1 else choose(shelves, deal)
            weak_value, middle, strong_value = pool
            strong = pool.count(strong_value)
            if weak_value == strong_value and weak_value == bottle_values(rules)[0] and 8 not in rules:
                strong = 0
            if incoming:
                hand = trim(tuple(sorted(hand + ((draw1,) if incoming == 1 else (draw1,draw2)))),
                            limit, maximum-current, left, current, rules)
            ranks = dict(hand)
            surviving = [(k,n-1) for k,n in hand if passive(k) and n > 1]
            if freeze:
                key, old_level = freeze
                if key in ranks:
                    ranks[key] = min(ranks[key], old_level)
            # Locked cards still occupy hand slots but cannot be played.
            keys = [k for k,_ in hand]
            locked = []
            if restricted(rules, hand):
                locked = [k for k in keys if not passive(k)]
            elif 9 in rules:
                locked = [k for k in keys if not passive(k) and
                          not level(k, ranks[k], (current,maximum), rules)]
            elif freeze and not old_level:
                locked = [key] * keys.count(key)
            if locked:
                keys = [k for k in keys if k not in locked]
            room = maximum-current
            tax = sum(passive(k) for k in keys)
            incoming = 1
            # Without information, every glass has the same probability.
            chance = strong/3
            identified = strong in (0,3)
            kiss = 0
            distinct = weak_value < middle < strong_value
            if distinct:
                # Three different values cannot be reduced to a binary
                # pattern. With no information use a random pair. A Check
                # reveals one glass and permits choosing it or an unknown.
                unknown = list(pool)
                shown = unknown.pop(int(reveal*3))
                if 1 in keys and current >= 1:
                    keys.remove(1)
                    if bonus < REVEAL[level(1,ranks[1],(current,maximum),rules)]:
                        shown, *unknown = pool
                    elif shown > middle:
                        shown, unknown[int(take*2)] = unknown[int(take*2)], shown
                own = glass_gain(shown, tax)
                foe = unknown[int(other*2)]
                if room <= glass_gain(strong_value, tax) and 6 in keys and current >= 2:
                    keys.remove(6)
                    own = incoming = 0
                elif 5 in keys and level(5,ranks[5],(current,maximum),rules):
                    keys.remove(5)
                    if proc < BELL[level(5,ranks[5],(current,maximum),rules)]:
                        foe = sum(unknown)
            if current >= 1 and 1 in keys and not identified and not distinct:
                keys.remove(1)
                rank = level(1,ranks[1],(current,maximum),rules)
                identified = bonus < REVEAL[rank]
                if strong == 1:
                    chance = 0
                    identified |= reveal < 1/3
                else:
                    chance = 0 if identified or reveal < 1/3 else .5
                    identified |= chance == 0
                if not identified and 1 in keys and (strong == 2 or 4 in keys or 2 in keys):
                    keys.remove(1)
                    identified, chance = True, 0
            # Check at the original level. Only spend Cool Off if the
            # remaining risk warrants it, before sampling the hidden drink.
            # Set up at full strength before any drop in meter.
            before = (current, maximum)
            if not distinct:
                blessing = level(4,ranks.get(4,0),before,rules) if strong and 4 in keys else 0
                doping = level(7,ranks.get(7,0),before,rules) if 7 in keys else 0
                # With two strong glasses one reveal always identifies a strong
                # target. A blind hit on the weak glass changes its value, too.
                weak = weak_value
                if blessing and strong == 2 and chance == 2/3:
                    if reveal < 1/3:
                        keys.remove(4)
                        weak = max(-99, min(99, weak * (1 + blessing)))
                        identified, chance = True, 0
                    else:
                        chance = .5
                known_strong = identified or strong == 2 and chance == .5
                low = glass_gain(weak, tax)
                high_gain = glass_gain(strong_value, tax)
                danger = room <= (high_gain if chance else low)
                # A known strong target can be stacked before cooling, then
                # taken with Kiss or left for Femme. Stop once it can overkill.
                boosted = strong_value
                while known_strong and blessing and 4 in keys and boosted < min(99, left + OVERKILL_MARGIN):
                    boosted = min(99, boosted*(blessing+1))
                    keys.remove(4)
                extra = boosted-strong_value
                transfer = current >= maximum-4 and 9 in keys and (strong or danger or left <= 2)
                skip = current >= 2 and 6 in keys and (danger or strong == 3)
                if danger and not (transfer or skip) and current >= 2 and 3 in keys:
                    rank = level(3,ranks[3],before,rules)
                    relief, loss = cool_effect(current, rank)
                    if relief > loss:
                        current -= relief
                        maximum -= loss
                        keys.remove(3)
                        room = maximum-current
                # Commit before sampling unresolved drinks.
                if transfer:
                    own = 0
                    first = 1 if strong and known_strong else int(take < strong/3)
                    kiss = max(0, glass_gain(boosted if first else weak, tax))
                    foe = strong_value if other < (strong-first)/2 else weak
                    locked = []
                    surviving = []
                    keys = [1]*(level(9,ranks[9],before,rules)-1)
                    ranks[1] = check_rank
                    incoming = 0
                elif skip:
                    keys.remove(6)
                    own = 0
                    pick_high = min(strong,2)/2 if identified else .75 if known_strong else strong/3
                    foe = (strong_value if other < pick_high else weak) + extra*(other < .5)
                    # Breakthrough rewards Checks, not ordinary random draws.
                    checks = SMASH_CHECKS[level(6,ranks[6],before,rules)]
                    keys += [1]*(int(checks) + int(proc < checks % 1))
                    ranks[1] = check_rank
                    incoming = 0
                elif 8 in keys and level(8,ranks[8],(current,maximum),rules) and room <= high_gain and chance:
                    keys.remove(8)
                    # Only the replaced glass becomes a fixed -3 or +9.
                    speed = COIN_SPEED[level(8,ranks[8],(current,maximum),rules)]
                    water = evidence.chance(speed, -3)[1] if evidence else .5
                    replacement = glass_gain(-3 if flip < water else 9, tax)
                    if replacement < room:
                        own = replacement
                        foe = strong_value if other < strong/3 else weak
                    else:
                        high = int(take < chance)
                        own = high_gain if high else low
                        if other < .5:
                            foe = 9
                        else:
                            pick = (other-.5)*2
                            foe = strong_value if pick < (strong-high)/2 else weak
                else:
                    pair = low + (high_gain if strong == 2 else low)
                    double_level = level(2,ranks[2],(current,maximum),rules) if 2 in keys else 0
                    use_two = (double_level and room > pair and
                               (strong == 0 and len(keys) + len(locked) < limit or
                                strong == 1 and identified and (extra or left <= strong_value or 7 in keys) or
                                strong == 2 and known_strong and boosted >= left and
                                (chance or left > strong_value or boosted >= left + OVERKILL_MARGIN)))
                    if use_two:
                        keys.remove(2)
                        own, foe, incoming = pair, boosted if strong else weak, 2
                        if proc < HALVE[double_level]:
                            own = halved(own)
                    else:
                        bell_level = level(5,ranks[5],(current,maximum),rules) if 5 in keys else 0
                        if bell_level and strong and (strong >= 2 or extra or chance == 0):
                            keys.remove(5)
                            bell = BELL[bell_level]
                        else:
                            bell = 0
                        high = int(take < chance)
                        own = high_gain if high else low
                        remain = strong-high
                        if other < bell:
                            foe = strong_value*remain + weak*(2-remain) + extra
                        else:
                            pick = (other-bell)/(1-bell)
                            foe = (strong_value if pick < remain/2 else weak) + extra*(pick < .5)
                    if doping and step < depth-1:
                        keys.remove(7)
                        surviving.extend([(100+doping,2)]*incoming)
            maximum, left = resolve_drinks(maximum, current + own - before[0],
                                          left, femme_cap, foe, kiss, rules)
            current = max(0,current+own)
            if step == 0:
                first_value += next_turn_value(maximum-current, left)
                if current < maximum and left <= 0:
                    first_finish += 1 + .4 * (left <= -OVERKILL_MARGIN)
                if freeze:
                    break
            if current >= maximum:
                busts += 1
                score -= (22 if left <= 0 else 85) * (.95**step)
                break
            if left <= 0:
                wins += 1
                overkill = left <= -OVERKILL_MARGIN
                overkills += overkill
                score += (85 + OVERKILL_BONUS * overkill) * (.95**step)
                break
            hand = trim(tuple(sorted(surviving + [(k,ranks.get(k,1)) for k in keys+locked if not passive(k)])),
                        limit, maximum-current, left, current, rules)
        else:
            room = maximum-current
            room_total += room
            need_total += left
            strength = reserve(hand, room, left, current, rules)
            # Heuristic target after the horizon: gain about half as much as Femme.
            margin = room + .65*strength - .52*left
            score += 68*margin/(12 + abs(margin))
    return Projection(score/samples, wins/samples, busts/samples, room_total/samples,
                      need_total/samples, overkills/samples, first_finish/samples, first_value/samples)


def best_discard_win(options):
    return max(options, key=lambda p: (p.wins, p.overkills, -p.busts))


def discard_options(you, femme, cards, required, draws, patterns, rules=(), evidence=None):
    if required < 1 or required > len(cards):
        return ()
    y,cap = you
    need = femme[1]-femme[0]
    limit = len(cards)-required
    budget = active.get()
    if comb(len(cards), required) <= 1024:
        hands = set(combinations(sorted(cards), limit))
    else:
        if budget:
            budget.incomplete = True
        hands = {trim(tuple(sorted(cards)), limit, cap-y, need, y, rules)}
    results: list[DiscardPlan] = []
    for hand in sorted(hands):
        if budget and results:
            try:
                budget.check()
            except Interrupted:
                break
        drop = tuple(sorted((Counter(cards)-Counter(hand)).elements()))
        value, wins, busts, _, _, overkills = forecast_details(
            y,cap,need,hand,limit,draws,patterns,0,12 if budget and budget.preliminary else 48,rules,femme_cap=femme[1],evidence=evidence,offset=0)
        value += 2*reserve(hand,cap-y,need,y,rules)
        results.append(DiscardPlan(drop,hand,value,wins,busts,overkills))
    reference = best_discard_win(results)
    def rank(p):
        allowed = allows_trade(reference.wins - p.wins, p.overkills - reference.overkills,
                               p.busts < reference.busts)
        return allowed, p.score, -p.busts, p.wins
    return tuple(sorted(results, key=rank, reverse=True))


def advise_discard(choice):
    return discard_options(choice.you, choice.femme, choice.cards, choice.required,
                           choice.draws, choice.patterns, choice.rules, choice.evidence)
