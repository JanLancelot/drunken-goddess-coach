from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from functools import lru_cache
from itertools import combinations_with_replacement, permutations
from math import comb, factorial, prod
from random import Random

from card_power import (BELL, COIN_SPEED, HALVE, NAMES, RESET_CHECK, REVEAL,
                        SMASH_CHECKS, OVERKILL_BONUS, OVERKILL_MARGIN,
                        cool_effect, glass_gain, halved, level, resolve_drinks)
from forecast import DEFAULT_DRAWS, DEFAULT_PATTERNS, draw_reserve, passive, projection, trim


@dataclass(frozen=True)
class Board:
    you: tuple
    femme: tuple
    pool: tuple
    known: tuple = (None, None, None)
    cards: tuple = ()
    boosts: tuple = (1, 1, 1)
    placed: bool = True
    turn: int = 1
    blocked: int = 0
    rules: tuple = ()
    change_cost: int | None = None
    coins: int | None = None
    patterns: tuple = ()  # (number of strong bottles, relative weight)
    reset_pool: tuple = ()  # (card id, unlocked rank), one per eligible card
    possible: tuple = ()  # candidate rows after a publicly observed replacement
    doping: int = 0  # Liver level already queued for the next draw
    hand_limit: int = 6
    draws: tuple = DEFAULT_DRAWS


@dataclass(frozen=True)
class RuleChoice:
    rule: int
    change_cost: int | None
    coins: int | None
    you: tuple
    femme: tuple
    cards: tuple
    turn: int
    blocked: int = 0
    rules: tuple = ()


SLOTS = ('Left', 'Center', 'Right')


def advise_rule(b):
    """Assess the visible proposal without assuming a particular replacement."""
    room = b.you[1] - b.you[0]
    need = b.femme[1] - b.femme[0]
    ready = [(k,r) for k,r in b.cards if level(k,r,b.you,b.rules)]
    escape = any(k in (3,6,9) for k,_ in ready)
    # Only pay to avoid significant risks. Changing can give another bad rule.
    if b.rule == 9:
        after = b.rules + (9,)
        locked = sum(not level(k,r,b.you,after) for k,r in ready)
        weakened = sum(0 < level(k,r,b.you,after) < level(k,r,b.you,b.rules) for k,r in ready)
        effect = f'Brain Fog locks {locked} of {len(ready)} playable cards'
        effect += f' and weakens {weakened}.' if weakened else '.'
        avoid = locked >= 2 or (room <= 5 and (locked or weakened))
    else:
        effects = {
            1: (room <= 2 and not escape, 'Double doubles drink values and coin amounts.'),
            2: (room <= 3 and not escape, 'Triple triples drink values and coin amounts.'),
            3: (False, 'Water can lower your meter by 3.'),
            4: (room <= 9 and not ready, 'Hellspirytus can add 9 to a drinker’s meter.'),
            5: (False, 'House specials become twice as likely.'),
            6: (b.femme[0] >= 10, 'Femme loses half her progress toward busting.'),
            7: (len(ready) >= 3, 'Your current tricks will be randomized.'),
            8: (room <= 5 and not escape, 'Every offered bottle will be at least 5.'),
            11: (room <= 9 and not ready, 'Only Water (−3) and Hellspirytus (+9) can appear.'),
            12: (len({k for k,_ in ready}) >= 2, 'You can use just one random card type.'),
            13: (b.femme[0] > 0, 'Positive drinks will lower Femme’s meter.'),
            14: (need <= 10, 'You need to overshoot Femme’s limit by at least 10.'),
            15: (bool(ready) and room <= 5, 'Bad Buzz replaces a random card and increases your gain.'),
            16: (len(ready) >= 2, 'Your usable cards will be hidden and shuffled.'),
            17: (room <= 10, 'Your limit falls by 10 unless you drink more than Femme.'),
            18: (bool(ready) and room <= 5, 'Random cards will be unusable this turn.'),
            19: (False, 'Playing tricks will cost coins.'),
        }
        if b.rule not in effects:
            return 'Review rule', 'Check the proposed effect in the game.'
        avoid, effect = effects[b.rule]
    if not avoid:
        return 'Accept', effect
    if b.change_cost is None or (b.change_cost and b.coins is None):
        return 'Check price', effect
    if b.change_cost and b.coins < b.change_cost:
        return 'Accept', effect + ' You cannot afford Change.'
    return 'Change', effect


def layouts(board):
    """No knowledge of permutations other than public reveals."""
    rows = board.possible or tuple(sorted(set(permutations(board.pool))))
    return tuple(row for row in rows
                 if all(v is None or row[i] == v for i, v in enumerate(board.known)))


def changed(row, i, value):
    return row[:i] + (value,) + row[i+1:]


def replace_glass(board, index, value):
    # Keep multiplicities. Seeing the new drink tells us nothing about the
    # old one, so the remaining drinks need not have a single fixed sum.
    rows = tuple(changed(row, index, value) for row in layouts(board))
    return replace(board, possible=rows, known=changed(board.known, index, value),
                   boosts=changed(board.boosts, index, 1))


@lru_cache(maxsize=64)
def reset_hands(pool, count):
    """Independent uniform replacements. Group equivalent hands by frequency."""
    if count == 0:
        return (((), 1),)
    if not pool:
        return ()
    if comb(len(pool)+count-1, count) <= 55:
        return tuple((hand, factorial(count) // prod(factorial(n) for n in Counter(hand).values()))
                     for hand in combinations_with_replacement(pool, count))
    # Bound the search on large hands. A fixed sample keeps the panel stable.
    rng = Random(41)
    return tuple(Counter(tuple(sorted(rng.choices(pool, k=count))) for _ in range(40)).items())


def amount(v, mult):
    return max(-99, min(99, v * mult))


def ranges(board):
    rows = layouts(board)
    return [sorted({amount(row[i], board.boosts[i]) for row in rows}) for i in range(3)]


@dataclass(frozen=True)
class Setup:
    key: int
    before: int
    after: int
    meter: int
    cap: int
    partner: int = 0


PARTNERS = {1:(4,2,5), 2:(4,1), 4:(9,5,2,1), 5:(4,1), 9:(4,1)}


def project_with_setup(board, current, cap, need, cards, limit, draw_count, samples):
    """Compare the next deal with and without each held upgrade."""
    rules = board.rules
    args = (current, cap, need, cards, limit, board.draws, board.patterns,
            draw_count, samples, rules)
    future = projection(*args, femme_cap=board.femme[1])
    if current <= board.you[0] or current >= cap:
        return future, 0, None
    best, setup = 0, None
    ranks = dict(cards)
    for key, rank in ranks.items():
        old = level(key, rank, board.you, rules)
        new = level(key, rank, (current,cap), rules)
        if new <= old:
            continue
        frozen = projection(*args, freeze=(key,old), femme_cap=board.femme[1])
        gain = future.first_value - frozen.first_value
        if gain > best:
            # Suggest a compatible held card only when the hand fits
            # without a discard. A new draw is never a promised combo.
            partner = 0
            if len(cards) + draw_count <= limit:
                partner = next((k for k in PARTNERS.get(key, ()) if
                                level(k, ranks.get(k,0), (current,cap), rules)), 0)
            best, setup = gain, Setup(key, old, new, current, cap, partner)
    # Credit only the best upgrade. Multiple cards may enable the same
    # finish, and the ordinary forecast already values future wins.
    return future, min(18, best), setup


@dataclass(frozen=True)
class Plan:
    move: str
    note: str
    score: float
    win: float
    bust: float
    own: float
    foe: float
    cost: float = 0
    future_win: float = 0
    future_bust: float = 0
    overflow: float = 0
    future_room: float = 0
    future_need: float = 0
    next_cap: int = 0
    overkill: float = 0
    future_overkill: float = 0
    sampled: bool = False
    steps: float = 0
    next_finish: float = 0  # Next deal only, including .4 extra for an overkill
    setups: tuple = ()  # (threshold crossed, probability-weighted bonus)

    @property
    def setup(self):
        return max(self.setups, key=lambda pair: pair[1])[0] if self.setups else None

    @property
    def setup_bonus(self):
        return sum(bonus for _,bonus in self.setups)

    @property
    def forced(self):
        return self.win == 1 and not self.sampled


def urgency(room, need):
    """How far behind are we in the meter race? One strong drink is five."""
    return max(0, min(1, .5 + (need - room) / 10))


def priority(plan, include_setup=True):
    # Among forced wins maximize overkill odds, then minimize setup.
    score = plan.score if include_setup else plan.score - plan.setup_bonus
    return (plan.forced, plan.bust < 1,
            round(plan.overkill, 10) if plan.forced else 0,
            -round(plan.steps, 7) if plan.forced else 0,
            round(score, 7), -plan.bust, -plan.cost, -plan.own,
            plan.foe if plan.forced else 0)


def worth_risk(play, safer):
    """Require a payoff for additional bust risk, even when trailing."""
    risk = play.bust - safer.bust
    if risk <= 1e-8:
        return True
    # Reject major sacrifices to projected win odds. Small sample changes
    # alone should not justify large risks. Give overkill partial credit.
    now = play.win - safer.win + .4 * (play.overkill - safer.overkill)
    later = play.future_win - safer.future_win
    projected = later + .4 * (play.future_overkill - safer.future_overkill)
    return later >= -.10 - 1e-8 and max(now, projected) >= .10 * risk - 1e-8


def improves_setup(play, baseline):
    """Do the upgraded cards actually buy a better finish than the alternative?"""
    later = play.future_win - baseline.future_win
    projected = later + .4 * (play.future_overkill - baseline.future_overkill)
    early = (play.win - baseline.win + .4 * (play.overkill - baseline.overkill)
             + play.next_finish - baseline.next_finish)
    return later >= -.10 - 1e-8 and projected >= -.05 - 1e-8 and max(early, projected) > 1e-8


def rank_plans(options):
    ranked = sorted(options, key=priority, reverse=True)
    # Follow the same risk rules with or without the threshold preference.
    def viable(plan):
        return not plan.bust or all(worth_risk(plan, other) for other in ranked)

    best = next(p for p in ranked if viable(p))
    if best.setups:
        ordinary = sorted(ranked, key=lambda p: priority(p, False), reverse=True)
        baseline = next(p for p in ordinary if viable(p))
        if best is not baseline and not improves_setup(best, baseline):
            best = next(p for p in ranked if p is baseline or
                        (improves_setup(p, baseline) and viable(p)))
    if best is not ranked[0]:
        ranked.remove(best)
        ranked.insert(0, best)
    return tuple(ranked)


def blend(title, note, branches, cost=0, steps=1):
    weight = sum(w for w, _ in branches)
    def avg(attr):
        return sum(w * getattr(p, attr) for w, p in branches) / weight
    setups = Counter()
    for w, plan in branches:
        if w:
            for setup, bonus in plan.setups:
                setups[setup] += w * bonus / weight
    return Plan(title, note, avg('score') - cost, avg('win'), avg('bust'),
                avg('own'), avg('foe'), avg('cost') + cost, avg('future_win'), avg('future_bust'), avg('overflow'),
                avg('future_room'), avg('future_need'), overkill=avg('overkill'),
                future_overkill=avg('future_overkill'),
                sampled=any(w and p.sampled for w,p in branches),
                steps=steps + avg('steps'), next_finish=avg('next_finish'), setups=tuple(setups.items()))


def advise(board):
    # The turn search uses the same public information on the shelf and
    # immediately after the shuffle. Only evaluate_offer uses the price.
    return _advise(replace(board, placed=True, turn=1, coins=None, change_cost=None))


@lru_cache(maxsize=32)
def _advise(board):
    if len(board.pool) != 3 or not layouts(board):
        raise ValueError('Pool changed • wait for the new bottles')
    penalty = sum(passive(k) for k,_ in board.cards)
    limit = max(0, board.hand_limit - board.blocked)
    draw_ranks = {k:r for k,r,_ in board.draws}
    check_rank = dict(board.cards).get(1, draw_ranks.get(1,1))
    f, fc = board.femme
    y, yc = board.you
    need = fc - f + (OVERKILL_MARGIN if 14 in board.rules else 0)
    pressure = urgency(yc - y, need)
    # Score actual outcomes before averaging. A possible quick finish is
    # worth more when the alternative is running out of room next turn.
    win_value = 120 + 35 * pressure
    bust_cost = 115 - 45 * pressure
    # A large redraw nested under every possible reveal would multiply
    # dozens of simulated hands by the whole setup tree.
    active = sum(k in NAMES for k,_ in board.cards)
    large_reset = bool(board.reset_pool and active and
                       comb(len(board.reset_pool)+active-2, active-1) > 55)

    @lru_cache(None)
    def outcome(own, foe, cool, transfer=0):
        relief, loss = cool_effect(y, cool)
        cap, gap = resolve_drinks(yc-loss, own, fc-f, fc, foe, transfer, board.rules)
        own = max(-y, own)
        foe = fc - f - gap
        bust = y + own >= cap
        goal = gap <= 0
        overkill = not bust and gap <= -OVERKILL_MARGIN
        # Terminal outcomes dominate. In ongoing turns compare meter progress,
        # adding a reserve penalty for approaching the player's limit.
        if bust:
            score = -bust_cost * (.65 if goal else 1)
        elif goal:
            score = win_value + OVERKILL_BONUS * overkill
        else:
            room = cap - y - own
            # The forecast already carries the lower meter AND lower limit.
            # Give immediate credit only for extra room needed to survive a
            # standard strong drink. Evaluate each possible drink separately.
            intake = own + relief
            gain = relief - loss
            room_without = room - gain
            protection = min(gain, max(0, 6 + penalty - room_without))
            progress = max(0, foe) / max(1, need)
            score = (42 * foe / fc + 12 * pressure * progress
                     - 48 * (intake-protection) / yc - 2 * (yc - loss - cap)
                     - 9 / max(1, room))
        return Plan('', '', score, float(goal and not bust), float(bust), own, foe,
                    next_cap=cap, overkill=float(overkill))

    @lru_cache(None)
    def finishes(rows, boosts, cool, mode, action_level):
        relief, _ = cool_effect(y, cool)
        options = []
        prefix = ['Cool Off'] if cool else []
        for i in range(3):
            rest = [j for j in range(3) if j != i]
            spot = SLOTS[i]
            cost = 1.2 if cool else 0
            if mode == 'Double-Fist':
                action = 'Double-Fist ' + ' + '.join(SLOTS[j] for j in rest)
                chance = HALVE[action_level]
                note = f'Leave {spot} for Femme. {chance:.0%} chance to halve your gain.'
                cost += .65
            elif mode == 'Breakthrough':
                action = 'Smash ' + spot
                note = 'Use Breakthrough. Skip your drink and leave the other two to choose from.'
                cost += 3
            elif mode == 'Bell':
                chance = BELL[action_level]
                action = 'Bell → take ' + spot
                note = f'{chance:.0%} chance Femme takes both. Failure modeled as a normal pick.'
                cost += 2
            elif mode == 'Pukey Kiss':
                action = 'Pukey Kiss → take ' + spot
                note = ('Last Call can reset between hits. Showing the worse order.'
                        if 14 in board.rules else 'Transfer your positive gain to Femme. This changes your next hand.')
                cost += 5
            else:
                action = 'Drink ' + spot
                note = 'Femme picks randomly from the two you leave.'
            branches = []
            for row in rows:
                a, b, c = [amount(row[j], boosts[j]) for j in [i]+rest]
                if mode == 'Double-Fist':
                    gain = glass_gain(b, penalty) + glass_gain(c, penalty)
                    branches.append((1-chance, outcome(gain-relief, a, cool)))
                    if chance:
                        branches.append((chance, outcome(halved(gain)-relief, a, cool)))
                elif mode == 'Breakthrough':
                    branches.extend((.5, outcome(-relief, v, cool)) for v in (b,c))
                elif mode == 'Pukey Kiss':
                    branches.extend((.5, outcome(-relief, v, cool, max(0, glass_gain(a, penalty)))) for v in (b,c))
                else:
                    chance_both = chance if mode == 'Bell' else 0
                    own = glass_gain(a, penalty)-relief
                    if chance_both:
                        branches.append((chance_both, outcome(own, b+c, cool)))
                    branches.extend(((1-chance_both)/2, outcome(own, v, cool)) for v in (b,c))
            title = ' → '.join(prefix+[action])
            # Preserve the joint outcomes. Evaluating just the mean would
            # miss lethal branches and card thresholds crossed by one drink.
            ongoing = Counter()
            for weight, result in branches:
                if weight and not result.bust and not result.win:
                    ongoing[(y+result.own,result.next_cap,fc-f-result.foe)] += weight
            mass = sum(w for w,_ in branches)
            options.append((blend(title, note, branches, cost, steps=1+bool(cool)),
                            tuple((w/mass, pos) for pos,w in ongoing.items())))
        return tuple(options)

    @lru_cache(None)
    def continuation(positions, kept, draw_count, bonus_check, samples):
        score = wins = overkills = busts = overflow = room_total = need_total = next_finish = 0
        setups = Counter()
        for probability, (current, cap, need) in positions:
            for chance, count in ((1-bonus_check, 0), (bonus_check, 1)):
                if not chance:
                    continue
                weight = probability * chance
                cards = tuple(sorted(kept + ((1,check_rank),)*count))
                excess = max(0, len(cards) + draw_count - limit)
                if len(cards) > limit:
                    cards = trim(cards,limit,cap-current,need,current)
                future, bonus, setup = project_with_setup(
                    board, current, cap, need, cards, limit, draw_count, samples)
                if setup:
                    setups[setup] += weight * bonus
                inventory = draw_reserve(cards,limit,cap-current,need,current,board.draws,draw_count)
                score += weight * (.58*future.score + 1.6*inventory + bonus)
                next_finish += weight * future.first_finish
                wins += weight * future.wins
                overkills += weight * future.overkills
                busts += weight * future.busts
                overflow += weight * excess
                room_total += weight * future.room
                need_total += weight * future.need
        return score,wins,busts,overflow,room_total,need_total,overkills,next_finish,tuple(setups.items())

    @lru_cache(None)
    def search(state, checks_left, can_flip, can_reset, fixed_from=None):
        rows = layouts(state)
        cards = state.cards
        ranks = dict(cards)
        def usable(key, meter=board.you):
            return level(key, ranks.get(key, 0), meter, board.rules)
        options = []
        cool_rank = usable(3)
        liver = state.doping or usable(7)
        for cool in ((0, cool_rank) if cool_rank else (0,)):
            relief, loss = cool_effect(y, cool)
            cap = yc - loss
            if cap <= y-relief:
                continue
            meter = (y-relief, cap)
            for key in (0, 2, 5, 6, 9):
                if key and not usable(key, meter):
                    continue
                mode = NAMES[key] if key else 'Drink'
                # Blessing can be applied before cooling. The final action
                # needs to be playable at the reduced meter and limit.
                plans = finishes(rows, state.boosts, cool, mode, usable(key, meter))
                drinks = 2 if key == 2 else 0 if key in (6, 9) else 1
                # After a redraw reduce the number of paths per hand to bound
                # the product of many redraws and many future deals.
                samples = (80 if cool_rank else 20) if can_reset else 6
                for plan, positions in plans:
                    if not positions:
                        options.append(replace(plan, future_win=plan.win, future_bust=plan.bust,
                                               future_overkill=plan.overkill))
                        continue
                    remaining = list(cards)
                    for spent in (key, 3 if cool else 0):
                        if spent:
                            remaining.remove((spent,ranks[spent]))
                    draws = drinks
                    bonus = 0
                    if key == 9:
                        remaining = [(1,check_rank)] * (usable(9,meter)-1)
                    elif key == 6:
                        checks = SMASH_CHECKS[usable(6,meter)]
                        bonus = min(1,checks)
                        if checks == 2:
                            remaining.append((1,check_rank))
                    for use in (False,True) if drinks and liver and not state.doping else (False,):
                        kept = remaining.copy()
                        if use:
                            kept.remove((7,ranks[7]))
                        if drinks and (use or state.doping):
                            kept.extend([(100+liver,1)]*drinks)
                        future,won,lost,overflow,room_left,still_need,overkills,next_finish,setups = continuation(
                            positions,tuple(sorted(kept)),draws,bonus,samples)
                        move, note = plan.move, plan.note
                        if use:
                            move = 'Doping → '+move
                            note = (f'Next draw gives {drinks} Lv. {liver} Liver '
                                    + ('cards.' if drinks == 2 else 'card.')
                                    + ' No protection this turn. ' + note)
                        cost = 1.2 if use else 0
                        options.append(replace(plan, move=move, note=note,
                                               score=plan.score+future-cost, cost=plan.cost+cost, steps=plan.steps+use,
                                               future_win=plan.win+won, future_bust=plan.bust+lost,
                                               overflow=overflow, future_room=room_left,
                                               future_need=still_need, future_overkill=plan.overkill+overkills,
                                               next_finish=next_finish, setups=setups))

        def spend(key):
            remaining = list(cards)
            remaining.remove((key, ranks[key]))
            return replace(state, cards=tuple(remaining))

        def best(next_state, checks=checks_left, flip=can_flip, reset=can_reset):
            return search(next_state, checks, flip, reset)[0]

        def targets(indices):
            # Swapping identical public slots leaves the search unchanged.
            seen = set()
            for i in indices:
                key = state.known[i], state.boosts[i]
                if key not in seen:
                    seen.add(key)
                    yield i

        # A blind Blessing is also a reveal. Optimize separately after each
        # possible displayed value, preserving repeated layouts after a flip.
        # Defer deterministic boosts until after information-gathering plays
        # and visit each multiset of known targets in just one order.
        bless = usable(4)
        if bless:
            after = spend(4)
            for i in targets(range(fixed_from or 0, 3)):
                values = Counter(row[i] for row in rows)
                factor = state.boosts[i] * (bless + 1)
                boosted = replace(after, boosts=changed(state.boosts, i, factor))
                title = 'Bless ' + SLOTS[i]
                if len(values) == 1:
                    value = rows[0][i]
                    if amount(value, factor) == amount(value, state.boosts[i]):
                        continue
                    follow = search(boosted, 0, False, can_reset, i)[0]
                    options.append(replace(follow, move=title+' → '+follow.move, steps=follow.steps+1,
                                           score=follow.score-1.6, cost=follow.cost+1.6))
                elif fixed_from is None:
                    branches = []
                    hints = []
                    for value, weight in sorted(values.items()):
                        follow = best(replace(boosted, known=changed(state.known, i, value)))
                        branches.append((weight, follow))
                        hints.append(f'{amount(value, factor)} → {follow.move}')
                    options.append(blend(title, 'After reveal\n'+'\n'.join(hints), branches, 1.6))

        if checks_left and usable(1) and len(set(rows)) > 1:
            bonus = REVEAL[usable(1)]
            after = spend(1)
            hidden = [i for i,v in enumerate(state.known) if v is None]
            for i in targets(hidden):
                others = [j for j in hidden if j != i]
                groups = defaultdict(float)
                for row in rows:
                    shown = changed(state.known, i, row[i])
                    groups[shown] += 1-bonus if others else 1
                    for j in others:
                        groups[changed(shown, j, row[j])] += bonus/len(others)
                branches = [(w, best(replace(after, known=k), checks=checks_left-1))
                            for k,w in groups.items() if w]
                note = 'Recheck the advice after the reveal.'
                options.append(blend('Check '+SLOTS[i], note, branches, .8))

        if can_flip and usable(8):
            after = spend(8)
            speed = COIN_SPEED[usable(8)]
            for i in targets(range(3)):
                branches = [(1, best(replace_glass(after, i, value), flip=False))
                            for value in (-3, 9)]
                water, hell = (priority(p) for _,p in branches)
                difference = (water > hell) - (water < hell)
                preferred = ('Both results tie.' if abs(difference) < 1e-7 else
                             'Prefer Water (−3).' if difference > 0 else 'Prefer Hellspirytus (+9).')
                timing = ' Aim early in the cycle.' if difference > 0 else ' Aim mid-cycle.' if difference < 0 else ''
                note = f'{preferred}{timing} Coin speed {speed}%. Modeled at 50/50. Recheck after the flip.'
                options.append(blend('Heaven or Hell → '+SLOTS[i], note, branches, 1.6))

        if can_reset and usable(10) and (state is board or not large_reset):
            remaining = spend(10).cards
            passive = tuple(card for card in remaining if card[0] not in NAMES)
            count = len(remaining)-len(passive)
            bonus = RESET_CHECK[usable(10)]
            pool = state.reset_pool
            check = (1, dict(pool).get(1, ranks.get(1, 1)))
            branches = []
            if count or bonus:
                for hand, weight in reset_hands(pool, count):
                    for chance, extra in ((1-bonus, ()), (bonus, (check,))):
                        if chance:
                            new = replace(state, cards=tuple(sorted(passive+hand+extra)))
                            branches.append((weight*chance, best(new, reset=False)))
            if branches:
                redraw = (f'Redraw {count} other active ' + ('card. ' if count == 1 else 'cards. ')
                          if count else '')
                note = redraw + f'Bonus Check chance {bonus:.0%}. Recheck the new hand.'
                redrawn = blend('Resetting Shot', note, branches, 1.5)
                sampled = bool(count and comb(len(pool)+count-1, count) > 55)
                options.append(replace(redrawn, sampled=sampled))
        return rank_plans(options)

    try:
        return search(board, 2, True, True)
    finally:
        search.cache_clear()
        finishes.cache_clear()
        outcome.cache_clear()
        continuation.cache_clear()


STANDARD_PATTERNS = DEFAULT_PATTERNS


@dataclass(frozen=True)
class Offer:
    change: bool
    reason: str
    keep: Plan
    roll: Plan


@lru_cache(maxsize=64)
def reroll_average(base):
    """Optimize separately after seeing each new shelf, before any reveals."""
    scale = (2 if 1 in base.rules else 1) * (3 if 2 in base.rules else 1)
    weak, strong = (-3, 9) if 11 in base.rules else (1, 5)
    if 8 in base.rules:
        weak = strong
    branches = []
    for count, weight in base.patterns or STANDARD_PATTERNS:
        if not weight:
            continue
        pool = (weak * scale,) * (3-count) + (strong * scale,) * count
        branches.append((weight, advise(replace(base, pool=pool))[0]))
    return blend('Change', '', branches)


def evaluate_offer(board):
    if board.placed or any(v is not None for v in board.known):
        raise ValueError('Change is only available before the shuffle')
    keep = advise(board)[0]
    roll = reroll_average(replace(board, pool=(), change_cost=None, coins=None,
                                  turn=1, boosts=(1,1,1)))
    price = board.change_cost
    change = False
    if keep.forced and not (roll.forced and roll.overkill > keep.overkill):
        reason = ('Every modeled outcome wins by at least 10.' if keep.overkill == 1 else
                  'The current plan wins in every modeled outcome.')
    elif price is None or price < 0:
        reason = 'Change price unavailable. Keep to avoid an unknown cost.'
    elif price and (board.coins is None or board.coins < price):
        reason = 'Balance unavailable.' if board.coins is None else 'Not enough coins to Change.'
    else:
        # Require a bigger advantage for expensive rolls or a low balance.
        # This is a preference in heuristic score units, not a game rule.
        margin = 0 if not price else 2 + .2*price + 10*price/board.coins
        gain = (OVERKILL_BONUS * (roll.overkill - keep.overkill)
                if keep.forced else roll.score - keep.score)
        # A setup bonus alone must also beat the alternative on the shelf.
        base_gain = gain - roll.setup_bonus + keep.setup_bonus
        if gain > margin >= base_gain and not improves_setup(roll, keep):
            gain = base_gain
        if not price and roll.forced and not keep.forced:
            change = True
            reason = 'Every modeled reroll gives a winning play.'
        elif gain <= 1e-7:
            reason = 'Keeping is at least as good on average.'
        elif gain <= margin:
            reason = 'The expected gain is too small for the price.'
        elif not worth_risk(roll, keep):
            reason = 'The payoff is too small for the added bust risk.'
        else:
            change = True
            if roll.overkill > keep.overkill + 1e-7 and roll.win >= keep.win:
                reason = 'A reroll improves your overkill odds.'
            elif roll.bust < keep.bust - 1e-7:
                reason = 'A reroll lowers your estimated bust risk.'
            elif roll.win > keep.win + 1e-7:
                reason = 'A reroll improves your estimated win chance.'
            else:
                reason = 'A reroll gives a better average turn.'
    return Offer(change, reason, keep, roll)
