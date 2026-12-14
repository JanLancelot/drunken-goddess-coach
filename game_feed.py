"""Read-only adapter for the two local Drunken Goddess Reflux builds."""
import hashlib
import math
import struct
import time
from collections import Counter
from dataclasses import replace
from pathlib import Path

import win32api
import win32gui
import win32process as process

from forecast import DEFAULT_DRAWS, DiscardChoice
from strategy import Board, NAMES, RuleChoice, layouts, level, replace_glass

# Object registry and typed Unreal class references in the verified executables.
BUILDS = {
    "aae6cb98ba6a8cc109ca9708174995a997b34c9e2d7ad2c29d2068f2975ae1b7":
        (0x891DB00, 0x8AFFFC8, 0x8B003D0, 0x8AFEDD0, 0x8B001C0, 0x8AFFC08, 0x8AFF908,
         0x8AFFCF8, 0x8AFF6C8, 0x8B003E8),
    "498b3bd52c0a5b8131d474858ada084de1a419ed41862414fde3948dd8784297":
        (0x8916980, 0x8AF8D40, 0x8AF91A8, 0x8AF7AB8, 0x8AF8DE8, 0x8AF8AE8, 0x8AF86E0,
         0x8AF8AB8, 0x8AF93D0, 0x8AF90E8),
}
EXE = 'PUKEY_GODDESS_SHOT_TRICK-Win64-Shipping.exe'


class Waiting(Exception):
    """A transition, unsupported state or missing game window."""


def require(ok, reason='Waiting for a stable turn'):
    if not ok:
        raise Waiting(reason)


class Match:
    def __init__(self):
        self.window = win32gui.FindWindow('UnrealWindow', 'Drunken Goddess Reflux')
        require(self.window, 'Waiting for Drunken Goddess Reflux')
        self.pid = process.GetWindowThreadProcessId(self.window)[1]
        self.handle = win32api.OpenProcess(0x0400 | 0x0010, False, self.pid)  # query + read only
        base = process.EnumProcessModules(self.handle)[0]
        path = Path(process.GetModuleFileNameEx(self.handle, base))
        require(path.name.lower() == EXE.lower(), 'Unexpected game executable')
        with path.open('rb') as f:
            digest = hashlib.file_digest(f, 'sha256').hexdigest()
        require(digest in BUILDS, 'Game updated • unsupported build')
        table, *classes = BUILDS[digest]
        self.registry = base + table
        (self.main_type, self.progress_type, self.drink_type, self.card_type,
         self.rule_type, self.state_type, self.hand_type, self.selection_type,
         self.soul_type) = (self.ptr(base + ref) for ref in classes)
        self.hand_widgets = []
        self.soul = 0
        self.next_hand_search = 0.0
        self.offer = None
        self.proposal = None
        self.choice_phase = None
        self.next_search = 0.0
        self.previous = None
        self.pending_flip = False
        self.main = self.progress = 0
        self.locate()

    def close(self):
        self.handle.Close()

    def read(self, address, size):
        require(65536 <= address < 2**47)
        return process.ReadProcessMemory(self.handle, address, size)

    def ptr(self, address):
        return struct.unpack('<Q', self.read(address, 8))[0]

    def integer(self, address):
        return struct.unpack('<i', self.read(address, 4))[0]

    def flag(self, address):
        return self.read(address, 1)[0]

    def array(self, address, limit=24):
        start, count, capacity = struct.unpack('<Qii', self.read(address, 16))
        require(0 <= count <= min(limit, capacity))
        return struct.unpack(f'<{count}Q', self.read(start, 8*count)) if count else ()

    def live(self, obj, kind):
        return obj and self.ptr(obj + 16) == kind and not self.integer(obj + 8) & 0x8010

    def objects(self):
        # Check registry metadata and object class headers only. Never scan
        # drink contents or hand data to find the active match.
        chunks = self.ptr(self.registry)
        count = self.integer(self.registry + 8)
        require(0 < count <= 1_000_000)
        for index in range(0, count, 65536):
            chunk = self.ptr(chunks + (index // 65536) * 8)
            rows = self.read(chunk, 24 * min(count-index, 65536))
            for flags, obj, _ in struct.iter_unpack('<QQQ', rows):
                if not obj or flags >> 32 & 0x10200000:
                    continue
                try:
                    yield obj, self.ptr(obj + 16)
                except (win32api.error, Waiting):
                    continue

    def locate(self):
        self.hand_widgets = []
        classes = {}
        depth = self.integer(self.hand_type + 0x38)
        require(0 <= depth < 40)
        for obj, kind in self.objects():
            if not self.main and kind == self.main_type and self.live(obj, kind):
                self.main = obj
            elif not self.progress and kind == self.progress_type and self.live(obj, kind):
                self.progress = obj
            elif kind == self.soul_type and self.live(obj, kind):
                self.soul = obj
            try:
                if kind not in classes:
                    classes[kind] = (depth <= self.integer(kind + 0x38) < 40 and
                        self.ptr(self.ptr(kind + 0x30) + 8*depth) == self.hand_type + 0x30)
                if classes[kind] and self.live(obj, kind):
                    self.hand_widgets.append((obj,kind))
            except (win32api.error, Waiting):
                continue
        self.next_hand_search = time.monotonic() + 2
        require(self.main and self.progress, 'Waiting for a match')

    def choice_widget_offset(self, kind):
        # Verify the native parent and full Blueprint property layout.
        size = self.integer(kind + 0x58)
        if size == 0x4fc:  # PlayDrinkToBoard
            widget, tail = 0x4e0, ((0x4e8,4), (0x4f0,8), (0x4f8,4))
        elif size == 0x4f5:  # SuggestChangeRules
            widget, tail = 0x4d8, ((0x4e8,8), (0x4f0,4), (0x4f4,1))
        else:
            return None
        depth = self.integer(self.state_type + 0x38)
        if not 0 <= depth < self.integer(kind + 0x38) < 40:
            return None
        if self.ptr(self.ptr(kind + 0x30) + 8*depth) != self.state_type + 0x30:
            return None
        field = self.ptr(kind + 0x50)
        for offset, size in ((0x4c8,8), (0x4d0,8), (0x4d8,8), (0x4e0,8), *tail):
            if not field or self.integer(field + 0x44) != offset or self.integer(field + 0x34) != size:
                return None
            field = self.ptr(field + 0x18)
        return widget if not field else None

    def find_choices(self):
        classes = {}
        found: dict[int, list] = {0x4e0: [], 0x4d8: []}
        for obj, kind in self.objects():
            try:
                if kind not in classes:
                    classes[kind] = self.choice_widget_offset(kind)
                offset = classes[kind]
                if offset and self.live(obj, kind) and self.ptr(obj + offset):
                    found[offset].append((obj,kind))
            except (win32api.error, Waiting):
                continue
        self.offer = found[0x4e0][0] if len(found[0x4e0]) == 1 else None
        self.proposal = found[0x4d8][0] if len(found[0x4d8]) == 1 else None

    def rule_choice(self, turn):
        # Accepting a proposal can start the bottle offer on the same turn.
        phase = (turn, self.integer(self.main + 0xd0) == 3)
        if self.choice_phase != phase:
            self.offer = self.proposal = None
            self.choice_phase, self.next_search = phase, 0
        if not (self.offer or self.proposal) and time.monotonic() >= self.next_search:
            self.next_search = time.monotonic() + 1
            self.find_choices()
        if not self.proposal or self.offer:
            return None
        try:
            obj, kind = self.proposal
            require(self.live(obj, kind))
            rule = self.ptr(obj + 0x4d0)
            widget = self.ptr(obj + 0x4d8)
            require(self.live(rule, self.rule_type) and self.ptr(obj + 0x4e0))
            require(self.integer(self.ptr(widget + 16) + 0x58) == 0x7e9)
            require(self.flag(widget + 0x780) == 1)
            key = self.integer(rule + 0x34)
            cost = self.integer(widget + 0x784)
            require(1 <= key <= 1000)
            coins = self.integer(self.progress + 0x238)
            cards, blocked = self.hand()
            you, femme = self.meter(0xb0), self.meter(0xb8)
            require(turn == self.integer(self.main + 0x37c) and rule == self.ptr(obj + 0x4d0))
            return RuleChoice(key, cost if 0 <= cost <= 1_000_000 else None,
                              coins if 0 <= coins <= 1_000_000_000 else None,
                              you, femme, cards, turn, blocked, self.active_rules())
        except (win32api.error, Waiting):
            self.proposal = None
            return None

    def price(self):
        try:
            if self.offer:
                obj, kind = self.offer
                require(self.live(obj, kind))
                widget = self.ptr(obj + 0x4e0)
                require(self.integer(self.ptr(widget + 16) + 0x58) == 0x7e9)
                # WB_Choise.UseMoneyCount must agree with RerollCost.
                cost = self.integer(widget + 0x784)
                if 0 <= cost <= 1_000_000 and cost == self.integer(obj + 0x4e8):
                    return cost
        except (win32api.error, Waiting):
            self.offer = None
        return None

    def patterns(self):
        # Distribution of strong/weak counts, independent of the next draw.
        try:
            addr = self.ptr(self.main + 0x2d0) + 0x188
            data, n, capacity = struct.unpack('<Qii', self.read(addr, 16))
            require(0 < n <= min(capacity, 32))
            rows = tuple(struct.iter_unpack('<iii', self.read(data, n*12)))
            require(all(0 <= s <= 3 and s+w == 3 and weight >= 0 for s,w,weight in rows))
            return tuple((s,weight) for s,_,weight in rows if weight)
        except (win32api.error, Waiting):
            return ()

    def public_meter(self, offset):
        status = self.ptr(self.ptr(self.main + offset) + 0x340)
        current, maximum = self.integer(status + 0x124), self.integer(status + 0x12c)
        require(0 <= current <= 200000 and 0 < maximum <= 100000)
        return current, maximum

    def end_meters(self):
        # The shelf may already have disappeared. Inspect only the same
        # public status meters, while attached to the same live match.
        try:
            if self.previous and self.previous.placed and self.live(self.main, self.main_type):
                turn = self.integer(self.main + 0x37c)
                you, femme = self.public_meter(0xb0), self.public_meter(0xb8)
                if turn == self.previous.turn == self.integer(self.main + 0x37c):
                    return turn, you, femme
        except (Waiting, win32api.error):
            pass
        return None

    def meter(self, offset):
        current, maximum = self.public_meter(offset)
        require(current < maximum, 'Round ending')
        return current, maximum

    def ranks(self):
        # Read the unlocked rank map, skipping free entries in the sparse array.
        addr = self.progress + 0x338
        count = self.integer(addr + 8)
        require(0 <= count <= 128)
        data = self.ptr(addr)
        bits = self.ptr(addr + 0x20) or addr + 0x10
        active = int.from_bytes(self.read(bits, (count+7)//8), 'little') if count else 0
        return dict(struct.unpack('<ii', self.read(data+i*16, 8))
                    for i in range(count) if active & (1 << i))

    def hand(self):
        return self.visible_cards(self.array(self.progress + 0x300, 50))

    def visible_cards(self, items):
        levels = self.ranks()
        visible = []
        blocked = 0
        for card in items:
            require(self.live(card, self.card_type))
            # Never inspect the identity of a sealed or face-down card.
            if self.read(card + 0x130, 2) != b'\0\0':
                blocked += 1
                continue
            key = self.integer(card + 0x34)
            visible.append((key, min(4, max(1, 1 + levels.get(key, 0)))))
        return tuple(sorted(visible)), blocked

    def capacity(self):
        base = self.integer(self.progress + 0x234)
        bonus = self.integer(self.soul + 0x250) if self.live(self.soul, self.soul_type) else 0
        return max(0, min(50, base + bonus))

    def draw_weights(self):
        # Only the unlocked normal draw table, never queued cards.
        try:
            ranks = self.ranks()
            draws = {}
            for card in self.array(self.progress + 0x2f0, 128):
                if not self.live(card, self.card_type) or self.read(card + 0x130,2) != b'\0\0':
                    continue
                weight = self.integer(card + 0x7c)
                if 0 < weight <= 100000 and self.flag(card + 0xa1):
                    key = self.integer(card + 0x34)
                    if key in NAMES:
                        draws[key] = (key,min(4,max(1,1+ranks.get(key,0))),weight)
            return tuple(sorted(draws.values())) or DEFAULT_DRAWS
        except (Waiting, win32api.error):
            return DEFAULT_DRAWS

    def discard_choice(self, turn):
        self.hand_widgets = [(w,c) for w,c in self.hand_widgets if self.live(w,c)]
        # A recreated hand widget may appear after loading a match.
        overflow = self.integer(self.progress + 0x308) > self.capacity()
        if (time.monotonic() >= self.next_hand_search and
            (not self.hand_widgets or (overflow and not any(self.flag(w + 0x568)
                                                           for w,_ in self.hand_widgets)))):
            self.locate()
        for widget,_ in self.hand_widgets:
            # Selection objects retain the last discard even after confirmation.
            if self.flag(widget + 0x568) != 1:
                continue
            selection = self.ptr(widget + 0x570)
            require(self.live(selection, self.selection_type), 'Reading discard choices')
            required = self.integer(selection + 0x58)
            eligible = self.array(selection + 0x38, 50)
            selected = self.array(selection + 0x48, 50)
            require(len(selected) <= required <= len(eligible) and required > 0
                    and not (Counter(selected)-Counter(eligible)), 'Reading discard choices')
            cards, blocked = self.visible_cards(eligible)
            marked, hidden = self.visible_cards(selected)
            result = DiscardChoice(self.meter(0xb0), self.meter(0xb8), cards, required,
                                   marked, blocked, hidden, turn, self.draw_weights(), self.patterns())
            require(self.flag(widget + 0x568) == 1 and selection == self.ptr(widget + 0x570)
                    and turn == self.integer(self.main + 0x37c))
            return result
        return None

    def reset_candidates(self):
        """Eligible unlocked cards plus special cards from the public drink options."""
        try:
            ranks = self.ranks()
            result = {}
            def add(card, basic=False):
                if not card or not self.live(card, self.card_type):
                    return
                if self.read(card + 0x130, 2) != b'\0\0' or not self.flag(card + 0xa1):
                    return
                if basic and self.integer(card + 0x7c) <= 0:
                    return
                key = self.integer(card + 0x34)
                if key in NAMES:
                    result[key] = min(4, max(1, 1 + ranks.get(key, 0)))
            for card in self.array(self.progress + 0x2f0, 128):
                add(card, basic=True)
            # DrinkDeckOptionMap contains strong and weak options, independent
            # of the shuffled order or the glass assignments.
            addr = self.main + 0xd8
            count = self.integer(addr + 8)
            require(0 <= count <= 16)
            if count == self.integer(addr + 0x34):
                drinks = self.array(self.progress + 0x2e0, 128)
                drinks = [d for d in drinks if self.live(d, self.drink_type)
                          and self.flag(d + 0x48) and not self.flag(d + 0x49)]
            else:
                data = self.ptr(addr)
                bits = self.ptr(addr + 0x20) or addr + 0x10
                active = int.from_bytes(self.read(bits, (count+7)//8), 'little')
                drinks = [d for i in range(count) if active & (1 << i)
                          for d in self.array(data + i*32 + 8, 128)]
            for drink in drinks:
                require(self.live(drink, self.drink_type))
                add(self.ptr(drink + 0xa0))
            return tuple(sorted(result.items()))
        except (win32api.error, Waiting):
            return ()

    def follow_cards(self, board):
        """Carry public evidence across card animations within one deal."""
        old = getattr(self, 'previous', None)
        if not (board.placed and old and old.placed and old.turn == board.turn
                and old.pool == board.pool):
            self.pending_flip = False
            old = None
        if old:
            board = replace(board, possible=old.possible, doping=old.doping)
            spent = Counter(old.cards) - Counter(board.cards)
            if spent.total() == 1 and len(old.cards) == len(board.cards)+1 and old.blocked == board.blocked:
                key, rank = next(iter(spent))
                if key == 7:
                    board = replace(board, doping=level(7, rank, old.you, old.rules))
                if key == 8:
                    self.pending_flip = True
        if board.placed:
            # The consumed card and the public result may arrive on different
            # polls. Reconstruct from old possibilities, never the erased value.
            for i, value in enumerate(board.known):
                if value not in (-3, 9) or (old and value == old.known[i]):
                    continue
                if self.pending_flip or not layouts(board):
                    before = old or replace(board, known=(None,)*3)
                    rows = replace_glass(before, i, value).possible
                    board = replace(board, possible=rows)
                    self.pending_flip = False
                    break
        self.previous = board
        return board

    def shelf(self):
        # This is the bottle list feeding the shelf and status UI. The
        # assignment to glasses is separate. Discard shelf order immediately.
        require(self.integer(self.main + 0xd0) == 3, 'Waiting for three bottles')
        def value(bottle):
            require(self.live(bottle, self.drink_type))
            return self.integer(bottle + 0x4c)
        pool = tuple(sorted(map(value, self.array(self.main + 0xc8, 3))))
        require(len(pool) == 3 and all(-99 <= n <= 999 for n in pool))
        return pool

    def glasses(self):
        handler = self.ptr(self.main + 0x1e8)
        slots = self.array(handler + 0x310)
        if not slots:
            return False, (None,)*3, (1,)*3
        require(len(slots) == 3, 'Glasses moving')
        def x(obj):
            return struct.unpack('<d', self.read(self.ptr(obj + 0x1b8) + 0x210, 8))[0]
        coords = sorted((x(obj), obj) for obj in slots)
        require(all(math.isfinite(k) for k, _ in coords) and
                all(coords[i+1][0]-coords[i][0] > 5 for i in (0, 1)), 'Shuffling')
        ordered = [obj for _, obj in coords]
        opened = tuple(self.flag(obj + 0x2ed) for obj in ordered)
        # Before the shuffle / during results all three can be face up.
        previous = getattr(self, 'previous', None)
        boosts = []
        for obj in ordered:
            require(not self.ptr(obj + 0x2f0), 'Glass selected • resolving')
            factor = struct.unpack('<f', self.read(obj + 0x2e8, 4))[0]
            require(1 <= factor <= 10000 and factor.is_integer())
            boosts.append(int(factor))
        # Blessing can reveal the last glass. Its visible multiplier
        # persists after the spent card disappears from the hand.
        require(sum(opened) < 3 or (previous and previous.placed and
                (max(boosts) > 1 or self.pending_flip or previous.possible or
                 any(k == 8 for k,_ in previous.cards))), 'Waiting for the next decision')
        known: list[int | None] = []
        for obj, public in zip(ordered, opened):
            if public != 1:
                known.append(None)
                continue
            # Never dereference DrinkData on a closed glass.
            require(self.flag(obj + 0x2ed) == 1)
            drink = self.ptr(obj + 0x2e0)
            require(self.live(drink, self.drink_type))
            known.append(self.integer(drink + 0x4c))
            require(self.flag(obj + 0x2ed) == 1)
        return True, tuple(known), tuple(boosts)

    def active_rules(self):
        rules = set(self.array(self.main + 0x2b8))
        rules.add(self.ptr(self.main + 0x2b0))
        return tuple(sorted(self.integer(rule + 0x34) for rule in rules if rule and
                           self.live(rule, self.rule_type)))

    def poll(self):
        require(win32gui.IsWindow(self.window) and
                process.GetWindowThreadProcessId(self.window)[1] == self.pid, 'Game closed')
        require(self.live(self.main, self.main_type) and self.live(self.progress, self.progress_type),
                'Match changed')
        turn = self.integer(self.main + 0x37c)
        # A playable shelf and the following glass choice can both be turn 0.
        # Validate the board itself before treating it as a decision.
        require(turn >= 0, 'Waiting for a match')
        discard = self.discard_choice(turn)
        if discard:
            self.previous, self.pending_flip = None, False
            return replace(discard, rules=self.active_rules())
        # Femme can propose a rule before the three-bottle shelf exists.
        # The deck in this phase is not a set of visible bottle choices.
        handler = self.ptr(self.main + 0x1e8)
        if handler and self.integer(handler + 0x318) == 0:
            choice = self.rule_choice(turn)
            if choice:
                self.previous, self.pending_flip = None, False
                return choice
        pool = self.shelf()
        you, femme = self.meter(0xb0), self.meter(0xb8)
        placed, known, boosts = self.glasses()
        cards, blocked = self.hand()
        pool_cards = self.reset_candidates() if any(k == 10 for k,_ in cards) else ()
        ids = self.active_rules()
        if placed:
            self.offer, self.proposal, self.next_search = None, None, 0
            cost, coins, patterns = None, None, ()
        else:
            cost = self.price()
            coins = self.integer(self.progress + 0x238)
            coins = coins if 0 <= coins <= 1_000_000_000 else None
            patterns = self.patterns()
            require(not self.array(self.ptr(self.main + 0x1e8) + 0x310))
        require(turn == self.integer(self.main + 0x37c) and pool == self.shelf())
        board = Board(you, femme, pool, known, cards, boosts, placed, turn,
                      blocked, ids, cost, coins, patterns, pool_cards)
        board = replace(board, hand_limit=self.capacity(), draws=self.draw_weights(),
                        patterns=patterns or self.patterns())
        return self.follow_cards(board)
