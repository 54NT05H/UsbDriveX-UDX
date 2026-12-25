# Detector evaluation

These figures come from a small synthetic timing exercise, not from live keyboard captures. The synthetic sequences are useful for checking the detector logic, but they do not establish real-world false-positive or detection rates.

## Inputs

- The human-like set used 60 sequences of 25 key-down events. `demo/human_sim.py` generated the timestamps, with mean gaps from 90 to 216 ms and `sigma = 0.42 * mean`.
- The uniform-burst set used 60 sequences of 25 key-down events. `demo/virtual_keyboard.py` generated them at 2, 5, 10, 15, 20, and 30 ms intervals, with 10 sequences per interval.
- The detector window was 10 inter-key gaps.

## Recorded results

| Thresholds | Human-like sequences flagged | Uniform bursts flagged |
| --- | ---: | ---: |
| `fast_mean_ms=25`, `max_cv=0.25`, `max_rate_per_sec=25` | 0/60 | 50/60 |
| `fast_mean_ms=35`, `max_cv=0.25`, `max_rate_per_sec=25` | 0/60 | 60/60 |

At the earlier threshold, none of the 30 ms sequences were flagged because their gaps exceeded the speed threshold and the sequence stayed below the rate limit. Raising the threshold to 35 ms caught those synthetic bursts.

The checked-in smoke test covers one generated human-like sequence and one short burst. It does **not** recreate all 120 sequences above, so treat the table as recorded results rather than a reproducible benchmark. A future evaluation should include live typing from different keyboards and users, repeatable seeds, and a script that prints these counts.
