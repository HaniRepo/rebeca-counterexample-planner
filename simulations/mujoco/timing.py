"""Trajectory timing law from our exact multi-wait formal model.

Delays are a chosen replay realization; formal verification quantifies over all six.
"""
from __future__ import annotations
from dataclasses import dataclass
import math


def discrete_arrival_times(waits: tuple[int, ...], ds: int, da: int) -> tuple[int, ...]:
    if len(waits) < 1 or any(type(w) is not int or w < 0 for w in waits):
        raise ValueError('Expected nonnegative integer waits w2..wn')
    if ds not in (0,1,2) or da not in (0,1):
        raise ValueError('Delay outside model domain')
    # Number of moves n=len(waits)+1. c0 tick0, c1 tick1.
    total=0
    ts=[0,1]
    for step,wait in enumerate(waits,start=2):
        total+=wait
        ts.append(step+total+ds+da)
    return tuple(ts)


@dataclass(frozen=True)
class ExecutionSchedule:
    arrivals: tuple[int, ...]
    seconds_per_tick: float = 1.0
    move_duration_sec: float = 0.88

    def __post_init__(self):
        if self.seconds_per_tick < 0.5 or not 0 < self.move_duration_sec < self.seconds_per_tick:
            raise ValueError('Choose move_duration < seconds_per_tick')
        if any(b<=a for a,b in zip(self.arrivals,self.arrivals[1:])):
            raise ValueError('Arrivals must be strictly increasing')

    def active_destination(self, seconds:float) -> int:
        """0 means hold initial cell; j means approach waypoint j."""
        for j in range(len(self.arrivals)-1,0,-1):
            if seconds>=self.arrivals[j]*self.seconds_per_tick-self.move_duration_sec:
                return j
        return 0

    def action(self, seconds:float) -> str:
        j=self.active_destination(seconds)
        if j==0 or seconds<self.arrivals[j]*self.seconds_per_tick-self.move_duration_sec:
            return 'WAIT'
        if seconds<=self.arrivals[j]*self.seconds_per_tick:
            return 'MOVE'
        if j==len(self.arrivals)-1:
            return 'GOAL_HOLD'
        return 'WAIT'


def hazard_active(start:int,end:int,seconds:float,seconds_per_tick:float)->bool:
    """Physical visualization convention: closed interval [L,U] in continuous tick units.

    NOT a proof of continuous-time occupancy; the formal world checks integer ticks.
    """
    return start*seconds_per_tick<=seconds<=end*seconds_per_tick + 1e-10
