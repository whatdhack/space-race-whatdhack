# Local sim vs server test stand

## Run 1 — ascent_v1, earth_kourou, az 38.55°, wind 7.18 m/s, payload 0, nominal (2026-12-12, $2,000)

| Metric | Server | Local sim | Diff |
|---|---|---|---|
| Outcome | success (auto-SECO) | success (auto-SECO) | — |
| Flight time | 512.0 s | 512.5 s | +0.1% |
| Liftoff mass | 567.44 t | 567.44 t | exact (confirms 4.21 t "other dry" rides on the stack) |
| Max-Q | 29,214 Pa | 29,143 Pa | -0.2% |
| Peak g | 5.00 | 5.00 | — |
| Stage sep altitude | 80.4 km | 82.2 km | +2% |
| Sep speed | 3,271 m/s | 3,269 m/s | -0.1% |
| Fairing jettison | T+221.0 s | T+216.5 s | |
| Orbit | 200.0 x 324.7 km | 200.0 x 339.3 km | apo +4.5% |
| Propellant remaining | 25.07 t | 24.95 t | -0.5% |

Verdict: local sim is trustworthy for ascent tuning (fuel margin within ~0.1 t).
Stage 1 is not auto-separated; the program's stage_sep command is what triggers it.
