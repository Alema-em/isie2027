# S1 quiet baseline (belief + EVI, after PASS-WITH-FIXES)

Eval on **second half** of S1 (~315 steps ≈ 5.25 h); limits fit on first half.
`query_fail_act_threshold=2`, carry-on-query-success, Act fallback.

| p_loss | seed | query rate | false_fault (failed protocols) | false_dispatch |
|-------:|-----:|-----------:|-------------------------------:|---------------:|
| 0.3 | 0 | 0.23 | 1 | 0 |
| 0.3 | 1 | 0.24 | 2 | 0 |
| 0.3 | 2 | 0.21 | 4 | 0 |
| 0.5 | 0 | 0.34 | 10 | 0 |
| 0.5 | 1 | 0.34 | 9 | 0 |
| 0.5 | 2 | 0.35 | 19 | 0 |

Re-run: `python algorithm/replay_compare.py --p-loss {0.3,0.5} --seed {0,1,2}`.
