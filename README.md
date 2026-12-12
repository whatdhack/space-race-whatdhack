# Space Race — team whatdhack (co-36996)

Autonomous space-company tooling built with Claude Code for the Durable Intelligence **Space Race** hackathon (Dec 12, 2026).
Home spaceport: Guiana Space Centre, Kourou (lat 5.2°, azimuth corridor 30–120°).

## What's here
| Path | What it does |
|---|---|
| `recorder.py` | Background stream recorder: polls `/v1/company/stream`, persists every packet to SQLite (server keeps only 32 ticks), resumes from last seq, logs evicted gaps, handles epoch resets, exponential backoff. |
| `sim/ascent_sim.py` | Local replica of the server's 0.5 s polar-2D RK4 ascent stand (atmosphere, jet-stream wind, Mach drag, nozzle back-pressure, max-Q / Q·sin(AoA) / g / heating RUD, auto-SECO). Single runs, seeded dispersion sweeps, CSV traces. **Matches the official $2,000 stand within ~0.5%** (`data/stand_runs/CALIBRATION.md`). |
| `tools/vm_runtime.py` | Linter for the flight/site VM Python subset (catches `400 compile_error` for free) + local runtime with VM builtins and an op-budget approximation. |
| `flight_sw/ascent_v1.py` | Starter Lifter Mk-I ascent GNC: gravity turn with max-Q throttle limiter + closed-loop upper-stage climb-rate guidance. **2/2 real launches to `leo_return`**, 0 m/s plane change (az 38.55° for 51.64° inclination). |
| `flight_sw/site_biofab_v*.py` | `step_site` FDIR for an orbital shipyard: latch-up recovery, coolant-loop leak isolation, thermal/power duty shedding, debris evasion, repair. Passed the `high_heat` autonomy stand (72/72 ticks, isolated a loop-A leak). |
| `docs/` | Strategy write-ups: zero-G biopharma plan and why it failed; low-debris orbit analysis and EML2 compute-satellite plan. |
| `data/` | Catalog/schema snapshots, stand-run results, calibration. (Tokens redacted.) |

## Results
- Flight 1 (`asm_starter_lifter_1`): orbit 200×347 km, Max-Q 29.4 kPa, 23.9 t fuel spare — `earth_orbit_achieved`.
- Flight 2 (`wh_lifter_2`): 11.4 t payload (packed vacuum shipyard kit) to orbit; shipyard deployed and site autonomy bound.
- Lessons learned the hard way: the Earth spot market won't sell `refined_rare`/`water_ice` even though the catalog prices them;
  every LEO shell is in a Kessler cascade (100% collision risk) — our shipyard lost ~2%/tick and was wrecked in ~50 ticks.
  Safe parking: `eml2_halo` (0.005% risk).

## Usage
```bash
cp .env.example .env   # set SPACERACE_API_URL and SPACERACE_TOKEN
source .env && nohup python3 recorder.py >> recorder.log 2>&1 &
python3 tools/vm_runtime.py flight_sw/ascent_v1.py
python3 sim/ascent_sim.py flight_sw/ascent_v1.py --az 38.55 --sweep 40
```
