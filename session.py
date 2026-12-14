"""Replayable public decisions and local history. No Windows or game access."""
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path
from threading import Event

from card_power import COIN_SPEED, NAMES, OVERKILL_MARGIN, level
from evidence import Effect, Evidence
from strategy import Board, RuleChoice, SLOTS
from forecast import DiscardChoice, passive


@dataclass(frozen=True, eq=False)
class Decision:
    board: Board | RuleChoice | DiscardChoice
    cancelled: Event = field(default_factory=Event)


class Session:
    def __init__(self, path=None):
        self.path = Path(path) if path else None
        self.writer = ThreadPoolExecutor(max_workers=1)
        self.error = ''
        self.current: Decision | None = None
        self.panel: dict | None = None
        self.ending: tuple | None = None
        self.time = float('-inf')
        self.disconnect()
        try:
            history = json.loads(self.path.read_text(encoding='utf8')) if self.path else {}
        except FileNotFoundError:
            history = {}
        except (OSError, ValueError):
            self.error = 'Cannot read history. Reset to resume saving.'
            history = {}
        self.flips: list[dict] = history.get('flips', [])
        self.events: list[dict] = history.get('events', [])

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        self.invalidate()
        self.writer.shutdown()

    def _write(self, snapshot):
        try:
            assert self.path
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.path.with_suffix('.tmp')
            temp.write_text(json.dumps(snapshot), encoding='utf8')
            temp.replace(self.path)
        except OSError:
            self.error = 'Local history write failed.'

    def save(self):
        if self.path and not self.error:
            # Rows are immutable after insertion. A single writer orders
            # corrections and reset behind outstanding writes.
            self.writer.submit(self._write, dict(flips=self.flips.copy(), events=self.events.copy()))

    def reset(self):
        self.disconnect()
        self.flips.clear()
        self.events.clear()
        self.error = ''
        self.save()

    def estimate(self, speed, target):
        attempts = [row for row in self.flips if row['speed'] == speed
                    and row.get('corrected', row['inferred']) == target]
        n = len(attempts)
        if n < 20:
            return n, .5
        hit = sum(row['drink'] == target for row in attempts)/n
        return n, .5 + (hit-.5)*(n-19)/(n+1)

    def correct(self, index, aim):
        if aim not in (-3, 9, None):
            raise ValueError('Unknown drink')
        self.flips[index] = dict(self.flips[index], corrected=aim)
        self.save()
        self.invalidate()

    def stats(self):
        results = [e for e in self.events if 'result' in e]
        compared = [e for e in self.events if 'followed' in e]
        return dict(losses=sum(e['result'] == 'loss' for e in results),
                    wins=sum(e['result'] == 'win' for e in results),
                    overkills=sum(e['overkill'] for e in results),
                    matched=len(compared), followed=sum(e['followed'] for e in compared),
                    forecasts=sum(e['forecasts'] for e in results),
                    forecast_wins=sum(e['forecast_wins'] for e in results),
                    within_span=sum(e['within_span'] for e in results))

    def meters(self, at, turn, you, femme):
        """Only accept a stable terminal pair after both meters updated.
        A single crossing during a drink animation is ambiguous.
        """
        b = self.previous
        if at < self.time or not isinstance(b, Board) or not b.placed or b.turn != turn:
            return
        self.time = at
        if (you == b.you or femme == b.femme or
                (you[0] < you[1] and femme[0] < femme[1])):
            self.ending = None
            return
        if not self.ending or self.ending[1:] != (you, femme):
            self.ending = at, you, femme
        elif at-self.ending[0] >= 1:
            self.resolved(at, turn, you, femme)

    def resolved(self, at, turn, you, femme):
        """Accept only post-resolution public meters from the open match."""
        if not self.previous or at < self.time or turn < self.previous.turn:
            return
        self.time = at
        lost = you[0] >= you[1]
        over = femme[0] >= femme[1] + OVERKILL_MARGIN
        if not lost and (femme[0] < femme[1] or (14 in self.previous.rules and not over)):
            return
        self.events.append(dict(at=at, turn=turn, result='loss' if lost else 'win',
                                overkill=over and not lost, forecasts=len(self.matched),
                                forecast_wins=sum(p['win'] for p in self.matched),
                                within_span=sum(not lost and turn < p['turn']+p['span']
                                                for p in self.matched)))
        self.save()
        self.disconnect()

    def _action(self, actual, expected=None, *, advice=None):
        row = dict(at=self.time, action=actual)
        advice = self.advice if advice is None else advice
        if advice:
            row['recommended'] = advice['action']
            if expected is not None:
                row['followed'] = expected
                if expected and 'win' in advice:
                    self.matched.append(advice)
        self.events.append(row)
        self.save()

    def invalidate(self):
        if self.current:
            self.current.cancelled.set()
        self.current = self.panel = None

    def disconnect(self):
        self.invalidate()
        self.ending = None
        self.previous: Board | RuleChoice | DiscardChoice | None = None
        self.effects: tuple[Effect,...] = ()
        self.stacking_confirmed = False
        self.rule_price: int | None = None
        self.last_offer: Board | None = None
        self.last_deal: Board | None = None
        self.matched: list[dict] = []
        self.pending_flip: tuple | None = None
        self.advice: dict | None = None

    def _cards(self, old, board):
        action = (self.advice or {}).get('action', '')
        if isinstance(old, Board) and not old.placed and isinstance(board, Board) and old.turn == board.turn:
            if board.placed and old.pool == board.pool:
                self._action('Lock In', action == 'Lock In')
            elif old.pool != board.pool and not board.placed:
                self._action('Change', action == 'Change')
        if isinstance(old, RuleChoice) and old.turn == board.turn:
            if isinstance(board, RuleChoice) and old.rules == board.rules and old.rule != board.rule:
                self.events.append(dict(turn=board.turn, rules=board.rules,
                                        proposal=old.rule, replacement=board.rule))
                self._action('Change', action == 'Change')
            elif isinstance(board, Board) and old.rule in board.rules:
                self._action('Accept', action == 'Accept')
        if isinstance(old, DiscardChoice) and isinstance(board, Board) and not old.blocked and not board.blocked:
            dropped = Counter(old.cards)-Counter(board.cards)
            if dropped.total() == old.required and not Counter(board.cards)-Counter(old.cards):
                self._action('Discard', dropped == Counter((self.advice or {}).get('drop', ())))
        if not (isinstance(old, Board) and isinstance(board, Board) and
                old.placed and board.placed and old.turn == board.turn and old.pool == board.pool):
            self.pending_flip = None
            return
        if any(1 < a < b for a,b in zip(old.boosts,board.boosts)):
            self.stacking_confirmed = True
        spent = Counter(old.cards) - Counter(board.cards)
        if spent.total() == 1 and len(old.cards) == len(board.cards)+1 and old.blocked == board.blocked:
            key, rank = next(iter(spent))
            if key == 8:
                speed = COIN_SPEED[level(key, rank, old.you, old.rules)]
                self.pending_flip = speed, self.advice or {}
            elif key in NAMES:
                matched = (self.advice or {}).get('card') == key
                actual = NAMES[key]
                if matched and key in (1,2,4,5,6,9):
                    # A Check can reveal two glasses. Score a target only
                    # when a single public change identifies the slot.
                    slots = []
                    if key == 1:
                        slots = [i for i in range(3) if old.known[i] is None and board.known[i] is not None]
                    elif key == 4:
                        slots = [i for i in range(3) if board.boosts[i] > old.boosts[i]]
                    if len(slots) == 1:
                        actual += ' ' + SLOTS[slots[0]]
                        matched = (self.advice or {}).get('slot') == slots[0]
                    else:
                        matched = None
                self._action(actual, matched)
        if self.pending_flip:
            seen = [(i,v) for i,v in enumerate(board.known) if v in (-3,9) and old.known[i] != v]
            if len(seen) == 1:
                speed, recommendation = self.pending_flip
                aim = recommendation.get('aim')
                slot, value = seen[0]
                actual = 'Heaven or Hell → ' + SLOTS[slot]
                self._action(actual, recommendation.get('card') == 8 and slot == recommendation.get('slot'),
                             advice=recommendation)
                self.flips.append(dict(at=self.time, turn=board.turn, speed=speed, slot=slot,
                                       drink=value, inferred=aim))
                self.pending_flip = None
                self.save()

    def _observe_effects(self, board):
        old = self.previous
        # A discard list can omit ineligible cards. Keep their ages in
        # the session, but only project the visible eligible copies.
        eligible_only = isinstance(board, DiscardChoice)
        copies = []
        missing = list(self.effects)
        for key, count in Counter(k for k,_ in board.cards if passive(k)).items():
            prior = [e for e in self.effects if e.key == key]
            # Preserve the younger copy when the older one expires.
            prior.sort(key=lambda e: e.acquired if e.acquired is not None else -1)
            for copy in prior[-count:]:
                copies.append(copy)
                missing.remove(copy)
            fresh = old and not old.blocked and 0 <= board.turn-old.turn <= 1
            for _ in range(count-len(prior)):
                copies.append(Effect(key, board.turn, board.turn+2) if fresh else Effect(key,None,None))
        self.effects = tuple(copies + missing if eligible_only else copies)
        return tuple(copies)

    def _observe_deal(self, b):
        if isinstance(b, RuleChoice):
            self.rule_price = b.change_cost
            return
        if not isinstance(b, Board):
            return
        old = self.last_deal
        if old and b.turn == old.turn+1:
            self.events.append(dict(turn=b.turn, before=old.rules, after=b.rules))
        if not old or old.turn != b.turn or (not b.placed and old.pool != b.pool):
            # Only assign an underlying pattern when the public table
            # determines it. Otherwise retain the joint shelf observation.
            patterns = {k for k,w in b.patterns if w}
            pattern = next(iter(patterns)) if len(patterns) == 1 else None
            self.events.append(dict(turn=b.turn, rules=b.rules, pattern=pattern, pool=b.pool))
        self.last_deal = b
        if not b.placed:
            last = self.last_offer
            if (last and b.turn == last.turn+1 and b.coins is not None and last.coins is not None
                    and b.rules == last.rules and b.coins >= last.coins):
                self.events.append(dict(income=b.coins-last.coins, rules=b.rules))
            self.last_offer = b
        self.save()

    def _evidence(self, board):
        effects = self._observe_effects(board)
        model = board.evidence or Evidence.for_position(board, effects)
        timing = tuple((speed, aim, *self.estimate(speed, aim))
                       for speed in COIN_SPEED[1:] for aim in (-3,9))
        transitions: Counter = Counter()
        shelves: Counter = Counter()
        income = []
        proposals: Counter[int] = Counter()
        for row in self.events:
            if 'after' in row and board.turn < row['turn'] <= board.turn+model.depth:
                transitions[row['turn'], tuple(row['before']), tuple(row['after'])] += 1
            elif ('replacement' in row and isinstance(board, RuleChoice) and board.rule == row['proposal']
                  and board.turn == row['turn'] and board.rules == tuple(row['rules'])):
                proposals[row['replacement']] += 1
            elif 'pool' in row and any(k in row['rules'] for k in (3,4,5,11)):
                shelves[tuple(row['rules']), row['pattern'], tuple(row['pool'])] += 1
            elif 'income' in row and tuple(row['rules']) == board.rules:
                income.append(row['income'])

        def supported(counts):
            totals: Counter = Counter()
            for key, n in counts.items():
                totals[key[:2]] += n
            return tuple((*key,n) for key,n in counts.items() if totals[key[:2]] >= 20)

        return replace(model, timing=timing, stacking_confirmed=model.stacking_confirmed or self.stacking_confirmed,
                       proposals=tuple(proposals.most_common()) if proposals.total() >= 20 else (),
                       shelves=supported(shelves) or model.shelves,
                       transitions=supported(transitions) or model.transitions,
                       income=sum(income)/len(income) if len(income) >= 3 else None,
                       bottle_price=self.last_offer.change_cost if self.last_offer else None,
                       rule_price=self.rule_price)

    def observe(self, at, board):
        if at < self.time:
            return self.current
        self.time = at
        self.ending = None
        if board == self.previous and self.current:
            return self.current
        if self.previous and board.turn < self.previous.turn:
            self.disconnect()
        if board != self.previous:
            self._cards(self.previous, board)
            self._observe_deal(board)
            self.advice = None
        self.invalidate()
        model = self._evidence(board)
        self.previous = board
        self.current = Decision(replace(board, evidence=model))
        return self.current

    def publish(self, decision, data):
        if not decision or decision is not self.current:
            return False
        prior, new = self.advice, data.get('_forecast')
        if self.panel and prior and new and prior['action'] != new['action']:
            if prior.get('forced') and not new.get('forced'):
                return False
            if not new.get('forced') and 'win' in new:
                danger = prior.get('now',0)-new.get('now',0) >= .05
                tied = all(abs(new[k]-prior[k]) <= .02000001 for k in ('win','overkill','bust'))
                if tied and not danger:
                    return False
        self.panel = data
        self.advice = data.get('_forecast')
        if self.advice:
            self.events.append(dict(at=self.time, advice=self.advice))
            self.save()
        return True
