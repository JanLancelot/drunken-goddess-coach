"""Cooperative wall-clock budget for one immutable public decision."""
from contextvars import ContextVar
from dataclasses import dataclass
from threading import Event
from time import monotonic


class Interrupted(Exception):
    pass


@dataclass
class Budget:
    deadline: float
    cancelled: Event
    preliminary: bool
    incomplete: bool = False

    def check(self):
        if self.cancelled.is_set() or monotonic() >= self.deadline:
            self.incomplete = True
            raise Interrupted


active: ContextVar[Budget | None] = ContextVar('analysis', default=None)


def analyze(decision, describe, seconds=2.9, preliminary=False):
    budget = Budget(monotonic()+seconds, decision.cancelled, preliminary)
    token = active.set(budget)
    try:
        data = describe(decision.board)
        if budget.incomplete:
            data['confidence'] += ' · Search incomplete'
        if preliminary:
            data['confidence'] += ' · Preliminary'
        return data
    finally:
        active.reset(token)
