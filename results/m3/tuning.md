# M3 tuning (tuning split only)

140 tuning runs, 11.31 h of healthy exposure after the 120 s warm-up. False alarm budget fixed before tuning: 0.3 per hour, 3 alarms. Every run scored with a calibration fitted without it.

## Thresholds

| Channel | Threshold |
|---|---|
| current | 6.509 |
| track | 5.905 |
| travel | 4.544 |
| speed | 4.881 |
| thermal | 3.581 |
| load | 1.163 |
| symmetry | 6.633 |
| quiet | 0.500 |

## Label confidence (residual)

| Label | Right share |
|---|---|
| backlash | 0.24 |
| friction | 0.00 |
| jam | 0.32 |
| overload | 0.00 |
| poor_cooling | 1.00 |

## Tuning result by fault kind

| Detector | Kind | Runs | Detected | False alarms | Per hour | Median delay [s] | Joint right | Kind right |
|---|---|---|---|---|---|---|---|---|
| baseline | healthy | 40 | â€“ | 0 | 0.00 | â€“ | â€“ | â€“ |
| baseline | overload | 20 | 0/20 | 0 | 0.00 | â€“ | â€“ | â€“ |
| baseline | friction | 20 | 4/20 | 0 | 0.00 | 264 | 0.75 | â€“ |
| baseline | jam | 20 | 4/20 | 0 | 0.00 | 194 | 1.00 | â€“ |
| baseline | backlash | 20 | 0/20 | 0 | 0.00 | â€“ | â€“ | â€“ |
| baseline | poor_cooling | 20 | 2/20 | 0 | 0.00 | 552 | 1.00 | â€“ |
| symmetry | healthy | 40 | â€“ | 0 | 0.00 | â€“ | â€“ | â€“ |
| symmetry | overload | 20 | 4/20 | 0 | 0.00 | 32 | â€“ | â€“ |
| symmetry | friction | 20 | 3/20 | 0 | 0.00 | 12 | 0.67 | â€“ |
| symmetry | jam | 20 | 4/20 | 0 | 0.00 | 14 | 0.00 | â€“ |
| symmetry | backlash | 20 | 2/20 | 0 | 0.00 | 81 | 0.50 | â€“ |
| symmetry | poor_cooling | 20 | 0/20 | 0 | 0.00 | â€“ | â€“ | â€“ |
| residual | healthy | 40 | â€“ | 2 | 0.23 | â€“ | â€“ | â€“ |
| residual | overload | 20 | 20/20 | 0 | 0.00 | 10 | â€“ | 0.00 |
| residual | friction | 20 | 15/20 | 0 | 0.00 | 8 | 0.80 | 0.00 |
| residual | jam | 20 | 12/20 | 0 | 0.00 | 6 | 0.75 | 0.75 |
| residual | backlash | 20 | 10/20 | 0 | 0.00 | 18 | 0.40 | 0.50 |
| residual | poor_cooling | 20 | 9/20 | 0 | 0.00 | 331 | 0.89 | 0.89 |

Calibration: `results/m3/calibration.json`. Made by `scripts/m3_tune.py`.
