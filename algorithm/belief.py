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


# Online normal baseline (PROTOCOL_NIGHTS_HELD_OUT.md). Locked before heldout-v1.
BASELINE_ALPHA = 0.02
BASELINE_Q_FREEZE = 0.25
BASELINE_SIGMA_T_MIN = 1.5
BASELINE_SIGMA_H_MIN = 5.0
BASELINE_DMU_T_MAX = 0.5
BASELINE_DMU_H_MAX = 2.0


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
    # --- online link + drift learning (Dirichlet / Beta priors) ---
    learn_online: bool = True
    # --- online normal baseline (ambient drift); off for frozen paper tables ---
    learn_baseline: bool = True
    baseline_alpha: float = BASELINE_ALPHA
    baseline_q_freeze: float = BASELINE_Q_FREEZE
    baseline_sigma_t_min: float = BASELINE_SIGMA_T_MIN
    baseline_sigma_h_min: float = BASELINE_SIGMA_H_MIN
    baseline_dmu_t_max: float = BASELINE_DMU_T_MAX
    baseline_dmu_h_max: float = BASELINE_DMU_H_MAX
    link_trials: float = 0.0
    link_losses: float = 0.0
    p_hat: float = 0.05
    # soft transition counts; prior mass keeps a,b near placeholders until data arrives
    ab_prior_strength: float = 30.0
    a_prior: float = 0.05
    b_prior: float = 0.20
    n00: float = 0.0
    n01: float = 0.0
    n10: float = 0.0
    n11: float = 0.0
    _last_seq: Optional[int] = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if self.normal is None:
            self.normal = Gaussian2(mu_t=26.0, mu_h=50.0, var_t=4.0, var_h=25.0)
        if self.excursion is None:
            self.excursion = Gaussian2(mu_t=33.0, mu_h=72.0)
        # Floor only for the online-baseline extension; frozen paper fits keep raw σ.
        if self.learn_baseline:
            self._floor_normal_spread()
        self.q_at_last_obs = self.q
        self.p_hat = max(0.01, float(self.p_hat))

    def _floor_normal_spread(self) -> None:
        assert self.normal is not None
        self.normal.var_t = max(self.normal.var_t, self.baseline_sigma_t_min**2)
        self.normal.var_h = max(self.normal.var_h, self.baseline_sigma_h_min**2)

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

    def _refresh_ab(self) -> None:
        """MAP a,b from soft transition counts + Dirichlet prior."""
        s = max(1e-9, float(self.ab_prior_strength))
        from0 = self.n00 + self.n01 + s
        from1 = self.n11 + self.n10 + s
        self.a = clip01((self.n01 + s * self.a_prior) / from0)
        self.b = clip01((self.n10 + s * self.b_prior) / from1)
        # keep away from 0/1 extremes for numerical stability
        self.a = min(0.5, max(0.005, self.a))
        self.b = min(0.5, max(0.005, self.b))

    def _count_transition(self, q_prev: float, q_next: float) -> None:
        q0 = clip01(q_prev)
        q1 = clip01(q_next)
        self.n00 += (1.0 - q0) * (1.0 - q1)
        self.n01 += (1.0 - q0) * q1
        self.n10 += q0 * (1.0 - q1)
        self.n11 += q0 * q1
        if self.learn_online:
            self._refresh_ab()

    def note_link_outcome(self, delivered: bool) -> None:
        """Explicit link trial (e.g. gateway saw a packet then dropped it).

        Live rule: do **not** call this for ambiguous missing reports. Prefer
        note_seq_gap on arrivals, and never inflate p̂ on a completed failed
        query protocol (that is silence / node fault, handled by fail streak).
        """
        if not self.learn_online:
            return
        self.link_trials += 1.0
        if not delivered:
            self.link_losses += 1.0
        self.p_hat = max(0.01, self.link_losses / max(1.0, self.link_trials))

    def note_seq_gap(self, seq: int) -> None:
        """Live p̂ from sequence gaps: missing seq numbers = loss; this packet = trial.

        heldout-v2.1: at most one lost trial per arrival. The held-out contract is
        one report per decision step; multi-packet firmware or a 60 s downsampled
        replay can jump seq by ≫1 without that many independent link losses, and
        counting them all drives p̂→1 and starves Query EVI.
        """
        if not self.learn_online:
            self._last_seq = seq
            return
        if self._last_seq is not None and seq >= self._last_seq + 1:
            step = seq - self._last_seq
            losses = min(max(0, step - 1), 1)
            # one trial for this arrival + capped losses for skipped seqs
            self.link_trials += float(1 + losses)
            self.link_losses += float(losses)
            self.p_hat = max(0.01, self.link_losses / max(1.0, self.link_trials))
        elif self._last_seq is None:
            self.link_trials += 1.0
            self.p_hat = max(0.01, self.link_losses / max(1.0, self.link_trials))
        self._last_seq = seq

    def predict(self, steps: int = 1, count_link: bool = True) -> None:
        """Missed observation(s): transition + age.

        count_link=False for physical silence (powered-off node): age the belief
        but do not treat it as Wi-Fi loss in p̂ (keeps Query/EVI usable).
        """
        steps = max(0, steps)
        self.q = self._predict_q_only(self.q, steps)
        self.delta += steps
        if steps > 0 and count_link:
            self.note_link_outcome(delivered=False)

    def update(
        self, t: float, h: float, use_rh: bool = True, count_link: bool = True
    ) -> None:
        """Delivered packet: predict one step, then Bayes update; age -> 0.

        heldout-v2 (PROTOCOL): excursion/normal likelihood is **T-only** on every
        path. The ``use_rh`` argument is kept for call-site compatibility and for
        the saturation health rule in the gateway; it does **not** enter the
        Gaussian likelihood. RH baseline EMA is also off (RH is not part of the
        online normal model under v2).

        count_link: if True, count a successful link trial (replay / synthetic).
        Live gateway should pass count_link=False and use note_seq_gap instead.
        """
        assert self.normal is not None and self.excursion is not None
        del use_rh  # likelihood is T-only (heldout-v2); health rule lives in server
        q_prev = self.q
        q_prior = self._predict_q_only(self.q, 1)
        ll0 = self.normal.loglik(t, h, use_rh=False)
        ll1 = self.excursion.loglik(t, h, use_rh=False)
        log_prior0 = math.log(max(1e-12, 1.0 - q_prior))
        log_prior1 = math.log(max(1e-12, q_prior))
        m = max(ll0 + log_prior0, ll1 + log_prior1)
        p0 = math.exp(ll0 + log_prior0 - m)
        p1 = math.exp(ll1 + log_prior1 - m)
        self.q = clip01(p1 / (p0 + p1))
        self.q_at_last_obs = self.q
        self.delta = 0
        if count_link:
            self.note_link_outcome(delivered=True)
        if self.learn_online:
            # soft EM-style count between last posterior and new posterior
            self._count_transition(q_prev, self.q)
        # Learn baseline from the pre-update belief (still "looked normal"), then freeze
        # once the new posterior says excursion. Heat must not teach heat as normal.
        self._maybe_learn_baseline(t, h, q_before=q_prev, learn_rh=False)

    def _maybe_learn_baseline(
        self, t: float, h: float, *, q_before: float, learn_rh: bool = True
    ) -> None:
        """EMA-update normal (mu, var) while belief says normal; freeze on excursions."""
        if not self.learn_baseline:
            return
        assert self.normal is not None
        if q_before >= self.baseline_q_freeze:
            return
        # heldout-v2: also freeze when T is far from the current normal (heat onset
        # before q has risen enough to hit q_freeze).
        sigma_t = math.sqrt(max(1e-12, self.normal.var_t))
        if abs(t - self.normal.mu_t) > 3.0 * sigma_t:
            return
        a = float(self.baseline_alpha)
        # Temperature mean with per-update step cap
        dmu_t = a * (t - self.normal.mu_t)
        cap_t = float(self.baseline_dmu_t_max)
        if dmu_t > cap_t:
            dmu_t = cap_t
        elif dmu_t < -cap_t:
            dmu_t = -cap_t
        self.normal.mu_t += dmu_t
        # EMA variance toward squared residual; floor at sigma_min
        resid_t = t - self.normal.mu_t
        self.normal.var_t = (1.0 - a) * self.normal.var_t + a * (resid_t * resid_t)
        self.normal.var_t = max(self.normal.var_t, self.baseline_sigma_t_min**2)
        if learn_rh:
            dmu_h = a * (h - self.normal.mu_h)
            cap_h = float(self.baseline_dmu_h_max)
            if dmu_h > cap_h:
                dmu_h = cap_h
            elif dmu_h < -cap_h:
                dmu_h = -cap_h
            self.normal.mu_h += dmu_h
            resid_h = h - self.normal.mu_h
            self.normal.var_h = (1.0 - a) * self.normal.var_h + a * (resid_h * resid_h)
            self.normal.var_h = max(self.normal.var_h, self.baseline_sigma_h_min**2)

    def peak(self) -> float:
        return max(self.q, 1.0 - self.q)


def synthetic_reading(c: int, rng) -> Tuple[float, float]:
    """Draw a noisy DHT-like reading for latent context c."""
    if c == 0:
        return rng.gauss(26.0, 1.2), rng.gauss(50.0, 3.0)
    return rng.gauss(33.5, 1.5), rng.gauss(73.0, 4.0)
