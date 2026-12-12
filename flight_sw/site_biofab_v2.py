import math

# Site autonomy for the zero-G biopharma shipyard (bp wh_biofab_yard_v1), team whatdhack.
# v2: leo_return debris was costing ~2% health/tick -> always power repairs, evade at lower risk.
# Runs once per tick (2,400 ops budget). Goals, in priority order:
#   1. survive: clear latch-ups, keep the bus inside 238..345 K, keep coolant loops healthy
#   2. keep power positive: shed production duty before the battery runs flat
#   3. produce: run zero_g_biopharma whenever inputs are on hand, at the highest safe duty
#   4. protect the vibration-sensitive recipe: only dodge debris when the risk is real

RECIPE = "zero_g_biopharma"
T_COLD = 250.0       # below this, heat the bus (freeze damage < 218 K, battery derate < 238 K)
T_WARM = 320.0       # above this, run both coolant loops
T_HOT = 340.0        # above this, cut duty (thermal throttle starts at 345 K, damage > 395 K)
BATT_LOW = 0.25      # below this, cut duty to save power for survival
BATT_OK = 0.45       # above this, allow full duty again
LOOP_MIN_KPA = 150.0 # a coolant loop below this pressure is treated as leaking
RISK_EVADE_PCT = 0.5 # debris collision risk (%) that justifies an evasive (disturbing) maneuver


def have_inputs(telem):
    return (telem.get("inv_refined_rare", 0.0) >= 0.25
            and telem.get("inv_silicon", 0.0) >= 0.2
            and telem.get("inv_water_ice", 0.0) >= 0.8)


def pick_loop(telem, want_dual):
    a_ok = telem.get("loop_a_kpa", 250.0) >= LOOP_MIN_KPA
    b_ok = telem.get("loop_b_kpa", 250.0) >= LOOP_MIN_KPA
    if want_dual and a_ok and b_ok:
        return 3
    if a_ok:
        return 1
    if b_ok:
        return 2
    return 3  # both degraded: run everything we have


def step_site(telem, mem):
    cmd = {"recipe": RECIPE, "cryocooler_kw": 0.0}
    temp = telem.get("bus_temp_k", 290.0)
    batt = telem.get("battery_pct", 1.0)
    if batt > 1.0:
        batt = batt / 100.0  # tolerate a 0..100 scale

    # --- 1. survival
    if telem.get("sel_latched", False):
        cmd["avionics_power_cycle"] = True
    if telem.get("edac_seu_count", 0) > 0:
        cmd["edac_scrub"] = True
    health = telem.get("health", 1.0)
    cmd["auto_repair"] = health < 0.999
    cmd["repair_kw"] = 40.0 if health < 0.999 else 0.0
    if mem.get("low_power", False):
        cmd["repair_kw"] = 15.0

    if temp < T_COLD:
        cmd["heater_kw"] = clamp((T_COLD - temp) * 1.5, 2.0, 25.0)
    else:
        cmd["heater_kw"] = 0.0
    cmd["coolant_loop"] = pick_loop(telem, temp > T_WARM)

    if telem.get("collision_risk_pct", 0.0) >= RISK_EVADE_PCT:
        cmd["evade_conjunction"] = True

    # --- 2. power management with hysteresis
    low = mem.get("low_power", False)
    if batt < BATT_LOW:
        low = True
    elif batt > BATT_OK:
        low = False
    mem["low_power"] = low

    # --- 3. production duty
    duty = 1.0
    if low:
        duty = 0.3
    if temp > T_HOT:
        duty = min(duty, clamp(1.0 - (temp - T_HOT) / 15.0, 0.0, 1.0))
    if telem.get("flare_active", False) or telem.get("cme_eta_ticks", 99) <= 1:
        duty = min(duty, 0.5)
    if telem.get("sel_latched", False) or telem.get("has_active_fault", False):
        duty = min(duty, 0.5)

    producing = have_inputs(telem)
    cmd["enabled"] = True
    cmd["duty_cycle"] = duty if producing else 0.0
    cmd["priority"] = 3

    # bookkeeping for our own telemetry analysis
    mem["ticks"] = mem.get("ticks", 0) + 1
    if producing:
        mem["prod_ticks"] = mem.get("prod_ticks", 0) + 1
    return cmd
