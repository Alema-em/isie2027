"""Query-before-dispatch protocol helpers.

Lock: docs/QUERY_BEFORE_DISPATCH.md
- timeout ~10 s inside a 60 s step
- r=2 retries → r+1=3 attempts
- fault evidence only after full protocol fails
- false-fault rate ≈ p_loss^(r+1); report separately from missed excursions
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class QueryProtocolConfig:
    timeout_s: float = 10.0
    retries: int = 2  # r
    decision_period_s: float = 60.0

    @property
    def max_attempts(self) -> int:
        return int(self.retries) + 1

    def fits_in_step(self) -> bool:
        return self.timeout_s * self.max_attempts <= self.decision_period_s


def false_fault_rate(p_loss: float, retries: int = 2) -> float:
    """P(healthy node fails all attempts) under i.i.d. loss."""
    p = min(1.0, max(0.0, float(p_loss)))
    return p ** (retries + 1)


def attempts_budget(timeout_s: float = 10.0, period_s: float = 60.0, retries: int = 2) -> int:
    """How many attempts fit in one decision step (cap at r+1)."""
    per = max(1e-6, timeout_s)
    fit = int(period_s // per)
    return max(1, min(retries + 1, fit))


if __name__ == "__main__":
    cfg = QueryProtocolConfig()
    print(cfg, "fits_in_step", cfg.fits_in_step(), "false_fault@0.3", false_fault_rate(0.3, cfg.retries))
