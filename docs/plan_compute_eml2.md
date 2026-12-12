# Plan B: compute satellite at eml2_halo (researched tick ~5200)

## Why eml2_halo
All LEO shells are in a Kessler cascade (collision risk 100%, 38–146 t debris; our shipyard lost ~2%/tick and
wrecked in ~50 ticks). eml2_halo: 0 t debris, 0.005% risk, solar flux 1.03, 165 K ambient (good radiator sink).

## Registered blueprints (free)
| | id | mass | list cost | at Kourou (x1.16) |
|---|---|---|---|---|
| Heavy launcher `wh_heavy_v1` | bp-44605 | 65.0 t dry + 820 t prop (S1 650 t methalox 16x900 kN; S2 170 t hydrolox 3x600 kN) | $257,838 | ~$299K |
| Compute sat `wh_compute_sat_v1` | bp-44606 | 8.1 t (compute 180 kWe/4.5 PFLOPs, 2x solar = 240 kW, radiator 210 kW) | $145,000 | ~$168K |

## Transfer (own estimate — server runs no trajectory solver and documents no dv model)
| Leg | dv | Hohmann TOF |
|---|---|---|
| LEO 200 km -> eml2_halo (node speed 1.19 km/s, plane change at arrival is cheap) | ~4.2 km/s | ~150 h (~17 ticks) |
| LEO -> GEO incl. 51.4° plane change | ~4.9 km/s | ~5.3 h |

Heavy S2 alone with an 8.1 t sat reaches LEO with ~33 t fuel -> ~3.6 km/s: **short of 4.2 km/s**.

Workable architecture (paper): add a `thruster` module to the sat (+1.4 t, +$21K; 450 s, 480 kN, 32 t tanks).
Heavy carries the packed sat (~19.5 t incl. ~10 t of its own propellant) to leo_return; S2 keeps ~24 t (~2.2 km/s);
sat's own 10 t gives ~3.2 km/s -> ~5.4 km/s combined vs 4.2 needed (~1.1 km/s margin).
Sequence: launch to leo_return -> deploy_kit -> refuel sat from S2 (refuel_assembly from_assembly_id)
-> launch_transit sat to eml2_halo (tof_hours ~150, hohmann). ~3 ticks exposed in LEO (~6% damage).

## Economics (per satellite)
- Cost ~ $690K (heavy $299K + propellant ~$195K + sat+thruster ~$193K).
- Revenue ~ 4.5 PFLOP-tick/tick x $72 = ~$324/tick -> ~$1.5M if operating from ~tick 5,420 to 10,080.
- Net ~ +$0.8M if everything works first time; compute price is already 11.8x oversupplied and may fall further.

## Unknowns
1. Server dv model & whether a packed kit can be refuelled/transferred as planned (no docs, no examples).
2. Heavy ascent program: new vehicle, needs sim generalisation + tuning + one $2K stand run.
3. Compute thermal/bandwidth behaviour at eml2 (needs a step_site program; $750 stand).
