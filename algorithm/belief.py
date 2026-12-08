"""Per-zone belief filter for industrial DHT11 monitoring.

HMM-style: predict with asymmetric Markov, then Bayes update on delivery.
On miss: predict only and increment belief age.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional, Tuple


def clip01(x: float) -> float:
    return 0.0 if x < 0.0 else 1.0 if x > 1.0 else x


@dataclass
class Gaussian2:
    """Diagonal Gaussian over [T, RH] (extend later to deltas)."""

    mu_t: float
    mu_h: float
    var_t: float = 4.0
    var_h: float = 25.0

    def loglik(self, t: float, h: float, use_rh: bool = True) -> float:
        lt = (t - self.mu_t) ** 2 / self.var_t + math.log(self.var_t)
        if not use_rh:
            return -0.5 * lt
        return -0.5 * (
            lt + (h - self.mu_h) ** 2 / self.var_h + math.log(self.var_h)
        )


@dataclass
class ZoneBelief:
    zone_id: int
    a: float = 0.05
    b: float = 0.20
    q: float = 0.1
    delta: int = 0
    # last posterior right after a successful delivery (for silence rule)
    q_at_last_obs: float = 0.1
    normal: Optional[Gaussian2] = None
    excursion: Optional[Gaussian2] = None

    def __post_init__(self) -> None:
        if self.normal is None:
            self.normal = Gaussian2(mu_t=26.0, mu_h=50.0)
        if self.excursion is None:
            self.excursion = Gaussian2(mu_t=33.0, mu_h=72.0)
        self.q_at_last_obs = self.q

    @classmethod
    def from_params_file(
        cls, zone_id: int, path: Optional[str] = None, **kwargs
    ) -> "ZoneBelief":
        """Load fitted normal/excursion Gaussians from belief_params.json if present."""
        import json
        from pathlib import Path

        p = Path(path) if path else Path(__file__).resolve().parent / "belief_params.json"
        a = kwargs.pop("a", 0.05)
        b = kwargs.pop("b", 0.20)
        if p.is_file():
            data = json.loads(p.read_text(encoding="utf-8"))
            zkey = str(zone_id)
            if zkey in data.get("zones", {}):
                a = float(data["zones"][zkey].get("a", a))
                b = float(data["zones"][zkey].get("b", b))
            n = data["normal"]
            e = data["excursion"]
            bel = cls(
                zone_id=zone_id,
                a=a,
                b=b,
                normal=Gaussian2(n["mu_t"], n["mu_h"], n["var_t"], n["var_h"]),
                excursion=Gaussian2(e["mu_t"], e["mu_h"], e["var_t"], e["var_h"]),
                **kwargs,
            )
            return bel
        return cls(zone_id=zone_id, a=a, b=b, **kwargs)

    def _predict_q_only(self, q: float, steps: int = 1) -> float:
        for _ in range(max(0, steps)):
            q = self.a * (1.0 - q) + (1.0 - self.b) * q
        return clip01(q)

    def predict(self, steps: int = 1) -> None:
        """Missed observation(s): transition + age."""
        self.q = self._predict_q_only(self.q, steps)
        self.delta += max(0, steps)

    def update(self, t: float, h: float, use_rh: bool = True) -> None:
        """Delivered packet: predict one step, then Bayes update; age -> 0.

        use_rh=False drops the humidity channel (sensor pegged at its ceiling).
        """
        assert self.normal is not None and self.excursion is not None
        q_prior = self._predict_q_only(self.q, 1)
        ll0 = self.normal.loglik(t, h, use_rh=use_rh)
        ll1 = self.excursion.loglik(t, h, use_rh=use_rh)
        log_prior0 = math.log(max(1e-12, 1.0 - q_prior))
        log_prior1 = math.log(max(1e-12, q_prior))
        m = max(ll0 + log_prior0, ll1 + log_prior1)
        p0 = math.exp(ll0 + log_prior0 - m)
        p1 = math.exp(ll1 + log_prior1 - m)
        self.q = clip01(p1 / (p0 + p1))
        self.q_at_last_obs = self.q
        self.delta = 0

    def peak(self) -> float:
        return max(self.q, 1.0 - self.q)


def synthetic_reading(c: int, rng) -> Tuple[float, float]:
    """Draw a noisy DHT-like reading for latent context c."""
    if c == 0:
        return rng.gauss(26.0, 1.2), rng.gauss(50.0, 3.0)
    return rng.gauss(33.5, 1.5), rng.gauss(73.0, 4.0)
