# Plan: zero-G biopharma pipeline (team whatdhack)

Researched at tick ~4800 of 10,080 (~3.7 h real time left).

## Why biopharma
- Earth demand sector `zero_g_manufacturing` has **zero world supply**: price is at the full base.
  Beamed energy (-72%) and orbital compute (-88%) are saturated.
- Recipe `zero_g_biopharma` (module `shipyard_core`, vibration-sensitive):
  `0.25 t refined_rare + 0.2 t silicon + 0.8 t water_ice -> 0.45 t zero_g_biopharma`
- All inputs can be bought at Kourou: ~$18.4K per batch -> 0.45 t sells for ~$108.8K on Earth ($241,800/t base).
  Each tonne of inputs launched is ~$87K of product.
- Product is only worth $12.6K/t at the leo_return hub; it must be **returned to Earth** to get the full price.
- Demand curve `P = P_base / (1 + 0.65 * Q/Q_cap)`, Q_cap ~139 t/tick now -> a few tonnes barely move the price.

## Pipeline
1. **Shipyard kit** (`register_blueprint`, frame `frame_orbital`):
   modules `shipyard_core` 4.2 t, `solar_array` 0.85 t (120 kW), `radiator` 1.0 t (180 kW), `battery_bank` 2.0 t (850 kWh).
   ~11.05 t, ~$146K at Kourou. Build with `packed: true`, launch inside a Starter Lifter's `kits`,
   then `deploy_kit` at leo_return. Needs a `step_site` program bound (mandatory off-Earth), then `set_policy recipe=zero_g_biopharma`.
   Power budget: draw ~24 kW x 1.4 + bus ~ 40 kW vs 120 kW x ~0.66 sunlit = ~79 kW average. Heat budget well within 196 kW rejection.
2. **Inputs**: ride in the same launch's `cargo` (payload limit ~13.5 t, so ~2 t of inputs on flight 2), more on later flights.
3. **Return capsule**: frame_orbital + heatshield + cargo_bay + thruster (~6.8 t dry, ~$88K) carrying product,
   deorbit via `launch_transit` (target_body earth), atmospheric_reentry flight program, chutes land <= 14 t on Earth.
4. **Sell**: `spot_trade` with negative `delta_tonnes` at the landing spaceport.

## Costs
| Item | Cost |
|---|---|
| Starter Lifter (each) | $231K |
| Propellant (each launch) | $124K |
| Shipyard kit | $146K |
| Return capsule | $88K |
| Inputs per batch | $18K |
| Flight 2 (lifter + fuel + shipyard + ~2 t inputs) | ~$530K |
| Flight 3 (lifter + fuel + capsule + ~6 t inputs) | ~$530K |

Break-even ~ 4.5 t of product returned (~10 batches). Cash $3.86M, credit line $2.5M.

## Unknowns (not in any doc)
1. **Batches per tick** — catalog only gives `fab_rate 1.0`, warmup `0.38 + 0.155/tick` up to mastery `1.12`.
   If ~1 batch/tick at full warmup, one 13 t cargo flight of inputs (~10 batches) is processed in ~10-15 ticks.
   Must be measured on the live shipyard (first deliverable of flight 2).
2. **Capsule design & deorbit mechanics** — how launch_transit from LEO to Earth works for a capsule, and whether it needs its own engine.
3. Whether `vibration_sensitive` is disturbed by our own arrivals/dockings at the node.
4. Whether `commission_shipyard_build` (renting Bluehats' berth) can run recipes — likely not; it fabricates spacecraft.

## Cheap de-risking steps
- Register the shipyard + capsule blueprints (no fee documented) and read the receipts for exact mass/cost.
- Write a `step_site` program; qualify it on the $750 autonomy stand.
- Write an `atmospheric_reentry` program; qualify on the $2,000 flight stand.
- Simulate the Starter Lifter ascent with an 11-13.5 t payload locally (free), then one stand run.
