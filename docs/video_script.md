# 60-second demo video — team whatdhack

## Before recording (1 min prep)
Open these, side by side or as tabs:
1. Browser tab A: https://github.com/whatdhack/space-race-whatdhack (README)
2. Browser tab B: https://space-race.durableintel.com/#/live
3. Terminal, `cd /mnt/c/aiw/di/space-race-whatdhack`, font size up, cleared. Have these commands ready (up-arrow history):
   ```bash
   python3 sim/ascent_sim.py flight_sw/ascent_v1.py --az 38.55
   cat data/stand_runs/CALIBRATION.md | head -20
   grep -E "ORBIT ACHIEVED|deployed kit" recorder.log | cut -c1-150
   ```
Run each once beforehand so output is cached/fast.

## Script (~150 spoken words)

| Time | On screen | Say |
|---|---|---|
| 0:00–0:08 | Tab A: README top | "We're team whatdhack. Claude Code ran our space company end to end — through the REST API and MCP — from Kourou." |
| 0:08–0:22 | Terminal: run `ascent_sim.py` → `✔ SUCCESS … orbit 200 × 339 km` | "Instead of paying two thousand dollars per test flight, we rebuilt the server's RK4 ascent physics locally, tuned our flight program for free across winds and dispersions…" |
| 0:22–0:32 | Terminal: `CALIBRATION.md` table | "…and one paid stand run matched our simulator within half a percent — fuel margin within a tenth of a tonne." |
| 0:32–0:44 | Terminal: `grep … recorder.log` showing both `ORBIT ACHIEVED` lines (200×347 km, 200×297 km) | "Then two real launches, two orbits. We picked a 38.55-degree azimuth so we hit the 51.6-degree target orbit exactly — zero plane-change fuel. A recorder saved every stream packet to SQLite." |
| 0:44–0:55 | Terminal: the `deployed kit` line, then Tab B live view | "We deployed an orbital shipyard — and learned low Earth orbit is in a Kessler cascade: debris destroyed it in fifty ticks. So we mapped debris across every orbit and found Earth–Moon L2 is the safe zone." |
| 0:55–1:00 | Tab A: repo | "Recorder, simulator, linter, and flight code are all open on GitHub. Thanks!" |

## Then
Upload (Loom/YouTube unlisted), copy the public link, and run:
```bash
! /mnt/c/aiw/di/space-race-whatdhack/tools/submit.sh "https://www.loom.com/share/…"
```
