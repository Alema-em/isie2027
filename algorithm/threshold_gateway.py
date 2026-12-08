"""Baselines: threshold (status quo) and periodic polling (+ Act on freshest over-limit)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional, Sequence

from bajis import Action, ZoneConfig


@dataclass
class LastValid:
    T: float
    RH: float
    age_steps: int = 0


@dataclass
class ThresholdLimits:
    T_max: float
    RH_max: float


def threshold_schedule(
    zones: Sequence[ZoneConfig],
    last_valid: Dict[int, Optional[LastValid]],
    limits: Dict[int, ThresholdLimits],
    budget: int = 1,
    use_query: bool = False,
    stale_delta: int = 1,
) -> Dict[int, Action]:
    """Industrial status quo: Act on over-limit; default no Query.

    Set use_query=True for the optional 'threshold + query on stale' variant.
    """
    over = []
    for z in zones:
        lv = last_valid.get(z.zone_id)
        lim = limits[z.zone_id]
        if lv is None:
            continue
        if lv.T > lim.T_max or lv.RH > lim.RH_max:
            over.append(z)
    over.sort(key=lambda z: z.weight, reverse=True)
    chosen = {z.zone_id for z in over[:budget]}
    out: Dict[int, Action] = {}
    for z in zones:
        if z.zone_id in chosen:
            out[z.zone_id] = Action.ACT
        elif use_query:
            lv = last_valid.get(z.zone_id)
            if lv is not None and lv.age_steps >= stale_delta:
                out[z.zone_id] = Action.QUERY
            else:
                out[z.zone_id] = Action.WAIT
        else:
            out[z.zone_id] = Action.WAIT
    return out


def periodic_poll_schedule(
    zones: Sequence[ZoneConfig],
    step: int,
    m: int,
    last_valid: Dict[int, Optional[LastValid]],
    limits: Dict[int, ThresholdLimits],
    budget: int = 1,
) -> Dict[int, Action]:
    """Query every zone every m steps; Act on freshest over-limit reading (B_t=1)."""
    m = max(1, int(m))
    out = {z.zone_id: Action.WAIT for z in zones}
    if step % m == 0:
        for z in zones:
            out[z.zone_id] = Action.QUERY

    over = []
    for z in zones:
        lv = last_valid.get(z.zone_id)
        lim = limits[z.zone_id]
        if lv is None:
            continue
        if lv.T > lim.T_max or lv.RH > lim.RH_max:
            over.append((z, lv.age_steps))
    # freshest = smallest age
    over.sort(key=lambda t: (t[1], -t[0].weight))
    for z, _age in over[:budget]:
        out[z.zone_id] = Action.ACT
    return out
