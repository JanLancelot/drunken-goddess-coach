"""Live public-information advisor for Drunken Goddess Reflux, Windows."""
import ctypes
import sys
import time
import tkinter as tk
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import win32api
import win32gui
from card_power import OVERKILL_MARGIN, cool_effect, effect, threshold
from forecast import DEPTH, DiscardChoice, advise_discard
from game_feed import Match, Waiting
from strategy import NAMES, SLOTS, RuleChoice, advise, advise_rule, evaluate_offer, level, ranges

DARK, PANEL, TEXT = '#191522', '#292335', '#fff5e7'
MINT, GOLD, DIM = '#80e6c3', '#ffb480', '#c5bbd0'
RULES = ('Normal', 'Double', 'Triple', 'Water', 'Hellspirytus', 'Inferno Seven',
         'Astaquila', 'Chaos', 'Sudden Death', 'Brain Fog', 'Special', 'Armageddon',
         'Limit', 'Decree', 'Last Call', 'Hangover', 'Blind Shuffle', 'Femme’s Blessing',
         'Prohibition', 'Trick Tax')


def format_cards(b):
    items = []
    for (k, rank), count in Counter(b.cards).items():
        lv = level(k, rank, b.you, b.rules)
        name = NAMES.get(k, 'Liver' if 101 <= k <= 104 else 'Bad Buzz' if 201 <= k <= 204 else 'Other')
        if k in NAMES:
            name += ' '+str(lv) if lv else ' (locked)'
        items.append(name + (f' ×{count}' if count > 1 else ''))
    if b.blocked:
        items.append(f'{b.blocked} hidden / sealed')
    return '   ·   '.join(items) or 'No cards'


def card_names(cards):
    def name(k):
        if 101 <= k <= 104:
            return f'Liver {k-100}'
        if 201 <= k <= 204:
            return f'Bad Buzz {k-200}'
        return NAMES.get(k, 'Other')
    return ', '.join(name(k) + (f' ×{n}' if n > 1 else '')
                     for k,n in Counter(k for k,_ in cards).items())


def cooling_preview(b):
    """Show the cost of cooling first, before spending any other card."""
    ranks = dict(b.cards)
    cool = level(3, ranks.get(3,0), b.you, b.rules)
    if not cool:
        return ''
    y, cap = b.you
    relief, loss = cool_effect(y,cool)
    new_cap = cap-loss
    counts = Counter(k for k,_ in b.cards)
    counts[3] -= 1
    changes = []
    for k,rank in ranks.items():
        if k not in NAMES or not counts[k]:
            continue
        before = level(k,rank,b.you,b.rules)
        after = level(k,rank,(y-relief,new_cap),b.rules)
        ceiling = level(k,rank,(new_cap-1,new_cap),b.rules)
        old_ceiling = level(k,rank,(cap-1,cap),b.rules)
        if after == before and ceiling == old_ceiling:
            continue
        name = NAMES[k] + (f' ×{counts[k]}' if counts[k]>1 else '')
        if before != after:
            name += f'  {effect(k,before)} → {effect(k,after)}'
            if after < before <= ceiling:
                name += f'  ·  back at {threshold(k,before,new_cap,b.rules)}'
        if ceiling < old_ceiling:
            if ceiling:
                name += f'  ·  Lv. {ceiling+1} unreachable at limit {new_cap}'
            else:
                name += f'  ·  unusable at limit {new_cap}'
        changes.append(name)
    if not changes:
        return ''
    return f'If you cool first    {y}/{cap} → {y-relief}/{new_cap}\n' + '\n'.join(changes)


def percent(chance):
    # A very small failure branch still matters when looking for a forced win.
    if 0 < chance < .01:
        return '<1%'
    if .99 < chance < 1:
        return '>99%'
    return f'{chance:.0%}'


def odds(label, win, overkill, bust):
    return (f'{label}   Win {percent(win)}   Overkill {percent(overkill)}'
            f'   Bust {percent(bust)}')


def turn_odds(label, plan):
    if plan.sampled:
        label += ' est.'
    return odds(label, plan.win, plan.overkill, plan.bust)


def target(b):
    goal = b.femme[1] + OVERKILL_MARGIN
    label = 'Overkill required' if 14 in b.rules else 'Overkill'
    return f'{label} at {goal}   ·   Femme needs +{goal-b.femme[0]}'


def setup_preview(plan):
    setup = plan.setup
    if not setup:
        return ''
    name = NAMES[setup.key]
    if setup.before:
        change = f'{name} Lv. {setup.before} → {setup.after}'
    else:
        change = f'{name} Lv. {setup.after} ready'
    text = f'If you hit {setup.meter}/{setup.cap}   ·   {change}'
    if setup.partner:
        text += f'\nNext turn, try it with {NAMES[setup.partner]}.'
    return text


def tradeoff(play, safer):
    if not safer or play.bust <= safer.bust + 1e-8:
        return ''
    # Name the largest improvement. Forecast probabilities include this turn.
    metrics = [('Win now', play.win, safer.win),
               ('Overkill now', play.overkill, safer.overkill),
               (f'{DEPTH+1}-turn win est.', play.future_win, safer.future_win),
               (f'{DEPTH+1}-turn overkill est.', play.future_overkill, safer.future_overkill)]
    label, high, low = max(metrics, key=lambda item: item[1]-item[2])
    if high <= low or percent(low) == percent(high):
        return ''
    return f'Bold play   ·   {label} {percent(low)} → {percent(high)}'


def forecast_label(turns, rules):
    active = [RULES[k] for k in rules if k in (9,13,14,17)]
    label = f'{turns}-turn est.'
    if not active:
        return label
    condition = f'{active[0]} stays' if len(active) == 1 else 'scoring rules stay'
    return f'{label} if {condition}\n'


def describe_discard(b):
    options = advise_discard(b)
    marked = len(b.selected) + b.selected_blocked
    data = dict(phase=f'TURN {b.turn}   /   DISCARD',
                meters=f'You   {b.you[0]} / {b.you[1]}       Femme   {b.femme[0]} / {b.femme[1]}',
                price=f'Selected {marked} of {b.required}    ·    Keep {len(b.cards)+b.blocked-b.required}')
    if not options:
        return dict(data, move='Check discard choices',
                    note='Too few visible cards to recommend the full selection.')
    best = options[0]
    wrong = Counter(b.selected)-Counter(best.drop)
    missing = Counter(best.drop)-Counter(b.selected)
    if b.selected_blocked:
        move = 'Review hidden selection'
    elif wrong:
        move = 'Unselect ' + card_names(wrong.elements())
    elif missing:
        move = 'Discard ' + card_names(missing.elements())
    else:
        move = 'Confirm discard'
    note = 'Keep ' + (card_names(best.keep) or 'no other visible cards') + '.'
    if b.blocked:
        note += ' Hidden cards excluded.'
    keys = {k for k,_ in best.keep}
    if any(201 <= k <= 204 for k,_ in best.drop):
        reason = 'Dropping Bad Buzz reduces the penalty on your drinks.'
    elif best.overkills and 4 in keys:
        reason = 'Keep Blessing to reach the overkill target.'
    elif 3 in keys and b.you[1]-b.you[0] <= 8:
        reason = 'Save Cool Off for room below your limit.'
    elif 1 in keys and (4 in keys or 2 in keys or 5 in keys):
        reason = 'Keep Check to find the right target for a combo.'
    else:
        reason = 'This hand scores highest for survival, finishing chances and future options.'
    return dict(data, move=move, glasses='Discard set    '+card_names(best.drop),
                note=note, target=target(b),
                odds=odds(forecast_label(DEPTH, b.rules), best.wins, best.overkills, best.busts),
                extra=reason)


def outlook(plan, rules=()):
    if plan.win + plan.bust >= 1-1e-8:
        return ''
    label = forecast_label(DEPTH+1, rules)
    if plan.future_win + plan.future_bust < .005:
        return (f'{label.rstrip()}\nGap to limit    You   {plan.future_room:.1f}    Femme   {plan.future_need:.1f}')
    return odds(label, plan.future_win, plan.future_overkill, plan.future_bust)


def describe(b):
    if isinstance(b, DiscardChoice):
        return describe_discard(b)
    if isinstance(b, RuleChoice):
        name = RULES[b.rule] if 0 < b.rule < len(RULES) else 'Special rule'
        move, reason = advise_rule(b)
        price = 'unknown' if b.change_cost is None else f'{b.change_cost} coins'
        wallet = f'    ·    Balance {b.coins}' if b.coins is not None else ''
        return {
            'phase': f'TURN {b.turn}   /   RULE CHOICE',
            'meters': f'You   {b.you[0]} / {b.you[1]}       Femme   {b.femme[0]} / {b.femme[1]}',
            'cards': format_cards(b),
            'move': move,
            'price': 'Change  ·  ' + price + wallet,
            'note': reason,
            'glasses': f'Proposed rule    {name}',
            'extra': 'Change rerolls the rule. Check the new proposal before accepting.',
        }
    rule = ' + '.join(RULES[i] if 0<i<len(RULES) else 'Special' for i in b.rules) or 'Normal'
    limits = []
    if any(k not in (1,2,3,4,5,6,7,8,9,11,14,15,16,18) for k in b.rules):
        limits.append('special rule')
    if any(k == 10 for k,_ in b.cards) and not b.reset_pool:
        limits.append('redraw pool unavailable')
    if b.blocked:
        limits.append('blocked cards')
    if any(101 <= k <= 204 for k,_ in b.cards):
        limits.append('passives')
    turn = 'OPENING' if b.turn == 0 else f'TURN {b.turn}'
    data = {
        'phase': f'{turn}   /   {rule.upper()}   /   '+('GLASSES' if b.placed else 'BOTTLES'),
        'meters':f'You   {b.you[0]} / {b.you[1]}       Femme   {b.femme[0]} / {b.femme[1]}',
        'cards':f'{len(b.cards)+b.blocked}/{b.hand_limit}    ' + format_cards(b)
                + (f'   ·   Doping {b.doping} active' if b.doping else ''),
        'power':cooling_preview(b),
        'target':target(b),
    }
    if not b.placed:
        decision = evaluate_offer(b)
        keep, roll = decision.keep, decision.roll
        price = ('price unknown' if b.change_cost is None else
                 'free' if not b.change_cost else f'{b.change_cost} coins')
        wallet = f'    ·    Balance {b.coins}' if b.coins is not None else ''
        first = keep.move.split(' → ')[0]
        next_step = {'Check': 'Check any glass', 'Drink': 'Drink any glass',
                     'Smash': 'Use Breakthrough', 'Bless': 'Use Blessing',
                     'Double-Fist': 'Use Double-Fist'}.get(first.split()[0], 'Use ' + first)
        if decision.change:
            next_step = 'Recheck the new bottles before spending again.'
        else:
            next_step += ' after the shuffle.'
        if any(i in b.rules for i in (3,4,5,6,7,8,11)) or any(
                v not in (1,2,3,5,10,15) for v in b.pool):
            limits.append('special bottles')
        if not b.patterns:
            limits.append('default weights')
        if limits:
            next_step += '  Partial model • ' + ', '.join(limits)
        return dict(data,
            move='Change' if decision.change else 'Lock In',
            price='Change costs ' + price + wallet if b.change_cost else 'Change  ·  ' + price + wallet,
            note=decision.reason,
            setup=setup_preview(roll if decision.change else keep),
            glasses='Bottles    ' + '   /   '.join(map(str, b.pool)),
            odds=turn_odds('Keep', keep),
            roll=odds('Roll est.', roll.win, roll.overkill, roll.bust),
            tradeoff=tradeoff(roll, keep) if decision.change else '',
            outlook=outlook(roll if decision.change else keep, b.rules),
            avg=f'Avg. gain (you / Femme)\nKeep   {keep.own:+.1f} / {keep.foe:+.1f}      Roll   {roll.own:+.1f} / {roll.foe:+.1f}',
            extra=next_step)

    plans = advise(b)
    best = plans[0]
    groups = ranges(b)
    title, note = best.move, best.note
    if any(title.count('Bless '+slot) > 1 or
           (b.boosts[i] > 1 and 'Bless '+slot in title) for i,slot in enumerate(SLOTS)):
        note = 'Check that the game lets you bless the same glass again. ' + note
    unlocked = dict(b.cards).get(3, 0)
    cool = level(3, unlocked, b.you, b.rules)
    y, cap = b.you
    relief, loss = cool_effect(y, cool)
    if 'Cool Off' in title:
        if title.startswith('Cool Off → Drink '):
            plain = next(p for p in plans if p.move == title.removeprefix('Cool Off → '))
            if plain.bust > best.bust:
                note = f'Bust risk drops from {percent(plain.bust)} to {percent(best.bust)}.'
        note = f'Cool Off puts you at {y-relief}/{cap-loss} before the shot. ' + note
    saving = title.startswith('Drink ') and cool and best.bust == 0 and best.win < 1 and 17 not in b.rules
    if title.startswith('Drink '):
        idx = SLOTS.index(title[6:])
        tied = [j for j,g in enumerate(groups) if g == groups[idx] and
                any(p.move == 'Drink '+SLOTS[j] and abs(p.score-best.score) < 1e-7
                    and p.overkill == best.overkill and p.win == best.win and p.bust == best.bust
                    for p in plans)]
        if len(tied)==3:
            title = 'Drink any glass'
        elif len(tied)==2:
            title = 'Drink ' + ' or '.join(SLOTS[j] for j in tied)
        if saving:
            note = f'Save Cool Off. Using it now lowers your limit to {cap-loss}.'
        if len(groups[idx]) == 1 and saving:
            note = f'Take {groups[idx][0]} to reach {round(y+best.own)}/{cap}. ' + note
        elif len(groups[idx]) == 1:
            note = f'Take {groups[idx][0]}. ' + note
        else:
            note = 'Possible values here: '+', '.join(map(str,groups[idx]))+'. '+note
    def cell(i):
        if len(groups[i]) == 1:
            return str(groups[i][0]) + ('*' if b.known[i] is None else '')
        return '?' + (f' ×{b.boosts[i]}' if b.boosts[i] != 1 else '')
    glasses = '     '.join(f'{s}  {cell(i)}' for i,s in enumerate(SLOTS))
    safer = next((p for p in plans[1:] if p.bust < best.bust - 1e-8), None)
    alternative = next((p for p in plans[1:] if abs(p.score-best.score) > .0001 and
                        p.bust < 1 and
                        p.move.split(' ')[0] != best.move.split(' ')[0]), None)
    extra = ''
    if best.overflow > .01:
        extra = f'Expected discards on the next draw   {best.overflow:.1f}'
        if limits:
            extra += '   ·   Partial model'
    elif limits:
        extra = 'Partial model • '+', '.join(limits)+'. Check effects in game.'
    elif saving:
        extra = f'Room below your limit now   {cap-y} → {cap-y+relief-loss} with Cool Off.'
        if cool < unlocked:
            upgrade = threshold(3,cool+1,cap,b.rules)
            if upgrade < cap:
                extra += f' Lv. {cool+1} becomes available at {upgrade}/{cap}.'
    elif best.forced and not alternative:
        extra = 'This play wins in every modeled outcome.'
    elif alternative and not safer:
        extra = turn_odds('Also  '+alternative.move+'\n', alternative)
    elif '*' in glasses:
        extra = '* Deduced from the remaining bottles'
    elif b.possible:
        extra = 'Odds include all possible values of the replaced drink.'
    else:
        extra = 'Each unknown layout has equal weight.'
    if safer:
        comparison = turn_odds('Safer   '+safer.move+'\n', safer)
        extra = comparison + ('\n'+extra if limits or best.overflow > .01 else '')
    return {
        **data, 'glasses':glasses, 'move':title, 'note':note,
        'tradeoff':tradeoff(best, safer),
        'setup':setup_preview(best),
        'odds':turn_odds('Turn', best),
        'outlook':outlook(best, b.rules),
        'avg':f'Avg change    You {best.own:+.1f}     Femme {best.foe:+.1f}',
        'extra':extra,
        'pool':('Original bottles   ' if b.possible else 'Pool   ')
               + ' / '.join(map(str,b.pool)) + ('    •    * deduced' if '*' in glasses else ''),
    }


class Coach:
    def __init__(self, root):
        self.root = root
        self.match = self.pending = self.current = None
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.calculation = None
        self.last_front = None
        self.attempt = 0
        self.compact = False
        root.title('Shot Coach')
        root.overrideredirect(True)
        root.attributes('-topmost',True)
        root.configure(bg=DARK, highlightthickness=1, highlightbackground='#655668')
        screen = root.winfo_screenwidth()
        self.width = int(min(480, max(320, screen*.218)))
        self.unit = self.width/360
        root.geometry(f'+{int(screen*.018)}+{int(root.winfo_screenheight()*.30)}')
        self.top = tk.Frame(root, bg=PANEL)
        self.top.pack(fill='x')
        self.labels = {}
        def label(key,size,color=TEXT,bold=False,top=False):
            widget=tk.Label(self.top if top else root, bg=PANEL if top else DARK, fg=color,
                            font=('Segoe UI',-round(size*self.unit),'bold' if bold else 'normal'),
                            anchor='w',justify='left',bd=0,wraplength=self.width-32)
            self.labels[key]=widget
            if top:
                widget.pack(side='left' if key=='logo' else 'right',padx=9,pady=6)
            return widget
        logo=label('logo',14,MINT,True,True)
        logo.configure(text='●   SHOT COACH',cursor='fleur')
        close=label('close',18,DIM,True,True)
        close.configure(text='×',cursor='hand2')
        close.bind('<Button-1>',lambda _:root.destroy())
        self.switch=label('switch',14,DIM,True,True)
        self.switch.configure(text='Fold',cursor='hand2')
        self.switch.bind('<Button-1>',self.toggle)
        for widget in (logo,self.top):
            widget.bind('<Button-1>',self.start_drag)
            widget.bind('<B1-Motion>',self.drag)
        for k,sz,c,bold in [('phase',12,GOLD,1),('meters',16,TEXT,1),('cards',14,DIM,0),
                            ('move',23,MINT,1),('price',15,TEXT,1),('note',15,TEXT,0),('glasses',16,TEXT,1),
                            ('pool',13,DIM,0),('setup',14,MINT,1),('tradeoff',14,GOLD,1),('target',15,MINT,1),('odds',14,GOLD,1),('roll',14,GOLD,1),
                            ('outlook',14,MINT,1),('avg',13,DIM,0),('power',13,GOLD,0),('extra',13,DIM,0)]:
            label(k,sz,c,bold)
        self.body=list(self.labels)[3:]
        self.message('Connecting…')
        root.after(80,self.tick)

    def start_drag(self,e):
        self.offset=e.x_root-self.root.winfo_x(),e.y_root-self.root.winfo_y()

    def drag(self,e):
        self.root.geometry('+%d+%d'%(max(0,e.x_root-self.offset[0]),max(0,e.y_root-self.offset[1])))

    def toggle(self,_):
        self.compact=not self.compact
        self.switch.config(text='Expand' if self.compact else 'Fold')
        self.layout()

    def layout(self):
        for key in self.body:
            self.labels[key].pack_forget()
        for key in self.body:
            if self.compact and key not in ('move','price','glasses','setup','tradeoff','target','odds','roll','outlook'):
                continue
            if self.labels[key].cget('text'):
                self.labels[key].pack(fill='x',padx=13,pady=(9 if key in ('move','phase','glasses','odds') else 2,3))
        self.root.update_idletasks()
        h=self.root.winfo_reqheight()+8
        self.root.geometry(f'{self.width}x{h}')

    def show(self,data):
        for k in self.body:
            self.labels[k].config(text=data.get(k,''))
        self.layout()

    def message(self,text):
        if self.current!=text:
            self.current=text
            self.show({'move':text})

    def tick(self):
        now=time.monotonic()
        try:
            if self.match is None:
                if now<self.attempt:
                    return
                self.attempt=now+3
                self.match=Match()
                self.message('Connected • waiting for bottles')
            front = win32gui.GetForegroundWindow()
            active = front in (self.match.window, win32gui.GetParent(self.root.winfo_id()),
                               self.root.winfo_id()) and not win32gui.IsIconic(self.match.window)
            if active != self.last_front:
                if active:
                    self.root.attributes('-alpha', 1.0)
                    self.root.attributes('-topmost', True)
                else:
                    self.root.attributes('-alpha', 0.0)
                self.last_front = active
            b=self.match.poll()
            if b!=self.pending:
                if self.calculation:
                    self.calculation.cancel()
                self.pending=b
                self.calculation=self.executor.submit(describe,b)
                self.message('Planning…')
            elif b!=self.current and self.calculation.done():
                # The worker only sees an immutable public board. A new poll
                # must still agree before displaying a completed calculation.
                self.show(self.calculation.result())
                self.current=b
        except Waiting as err:
            self.pending=None
            self.message(str(err))
            if self.match and str(err) in ('Match changed','Game closed'):
                self.match.close()
                self.match=None
                self.last_front=None
                self.root.attributes('-alpha',1.0)
        except (win32api.error, OSError):
            self.pending=None
            self.message('Reconnecting to game…')
            if self.match:
                self.match.close()
                self.match=None
                self.last_front=None
                self.root.attributes('-alpha',1.0)
        except ValueError as err:
            self.message(str(err))
        finally:
            self.root.after(300,self.tick)


if __name__=='__main__':
    kernel=ctypes.windll.kernel32
    kernel.CreateMutexW.restype=ctypes.c_void_p
    mutex=kernel.CreateMutexW(None,False,'Local\\DrunkenGoddessShotCoach')
    if kernel.GetLastError()==183:
        sys.exit(0)
    ctypes.windll.user32.SetProcessDPIAware()
    window=tk.Tk()
    panel=Coach(window)
    window.mainloop()
