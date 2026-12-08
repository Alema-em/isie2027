from pathlib import Path

root = Path(__file__).resolve().parents[1]
files = ["algorithm/belief.py", "algorithm/bajis.py", "algorithm/simulate_multizone.py"]

header = """# Paste into Claude — Round 2 (line-level code review)

Copy everything below the line into Claude (or attach the three `.py` files plus this prompt).

---

```text
ISIE 2027 second-opinion round 2 — LINE-LEVEL CODE REVIEW
Deadline: 15 Dec 2026. Days left: ~12.

## What changed since your Round 1 reply
We accepted your critique. We did NOT put synthetic numbers in the Sir email as results.
Fixes in simulate_multizone.py v1:
- shared traces via separate RNG streams (latent / noise / loss)
- timer step: every zone updates OR ages once per step
- Act resets latent + belief
- episode served + mean time-to-inspect
- baselines share eligible_q threshold (fairer Act usage)
- hetero zones + likelihood mismatch option
- BAJIS vs Max-q disagreement on contention steps

Updated Sir email: asks him to lock Act semantics + ell + heterogeneity; admits identical-zone argmax-q collapse.
ONE_PAGE_SPEC.md now states the argmax-q limitation explicitly.

## New sanity numbers (NOT paper evidence; hetero=True, mismatch=True, eligible_q=0.45)
policy        regret±CI   acts/step  ep_served±CI  mean_tti  disagree
bajis         2.108±0.520     0.455  0.990±0.006     2.22   0.50±0.07
max_q         2.580±0.484     0.439  0.987±0.005     2.39
age_first     2.462±0.559     0.442  0.989±0.006     2.42
round_robin   2.335±0.513     0.441  0.990±0.005     2.30
oracle        0.162±0.039     0.593  0.997±0.003     0.56

## Questions
1) Line-level bugs / wrong physics in the three files below?
2) Is disagreement ~0.50 under hetero enough to claim age/heterogeneity matters, or still weak?
3) Any remaining reason this sanity table would mislead Sir if mentioned only as a pipeline check?
4) Approve mailing the revised EMAIL_TO_SIR.md tomorrow morning?
5) Exact next 3 actions after mail (still hardware-first)?
6) Updated verdict: GO / GO-WITH-CUTS / TOO-AMBITIOUS?

Full source follows after this fence.
```

"""

parts = [header]
for rel in files:
    text = (root / rel).read_text(encoding="utf-8")
    parts.append(f"## FILE: `{rel}`\n\n```python\n{text}\n```\n")

out = Path(__file__).with_name("CLAUDE_ROUND2_PROMPT.md")
out.write_text("\n".join(parts), encoding="utf-8")
print(f"wrote {out} ({out.stat().st_size} bytes)")
