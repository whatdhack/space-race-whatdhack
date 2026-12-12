#!/usr/bin/env python3
"""Local replica of the Space Race 0.5 s polar-2D RK4 ascent stand (SKILL.md section 4.1).

Free, deterministic, and fast — use it to tune `def step(telem, mem)` ascent programs before
paying $2,000 per server test-stand run. Physics follows the published equations; items the
docs leave unspecified are marked ASSUMPTION and should be calibrated against one real
stand run.

Usage:
    python3 sim/ascent_sim.py flight_sw/ascent_v1.py                       # nominal, home spaceport
    python3 sim/ascent_sim.py flight_sw/ascent_v1.py --az 38.55 --wind 7.2
    python3 sim/ascent_sim.py flight_sw/ascent_v1.py --sweep 50            # seeded dispersions
    python3 sim/ascent_sim.py flight_sw/ascent_v1.py --csv run.csv         # full trajectory
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import random
import sys
from dataclasses import dataclass, field

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from vm_runtime import load_step_function  # noqa: E402

# ---------------------------------------------------------------- Earth constants (SKILL.md 4.1/4.2)
G0 = 9.80665
MU = 398600.4418e9            # m^3/s^2
R_E = 6_371_000.0             # m
RHO0 = 1.225
P0 = 101_325.0
H_SCALE = 8_400.0
ATM_TOP = 110_000.0
TEMP0 = 288.0
GAMMA_R = 401.8
K_SG = 1.7415e-4
PARKING_ALT = 220_000.0
MIN_SAFE_PERI = ATM_TOP + 35_000.0      # 145 km
JET = (11_500.0, 4_200.0, 26.0)         # peak_alt, width, amp
DT = 0.5

ISP_BASE = {"kerolox": 342.0, "methalox": 378.0, "hydrolox": 455.0}


@dataclass
class Stage:
    name: str
    dry_t: float
    prop_t: float
    engines: int
    f_vac_engine_kn: float
    eps: float
    propellant: str
    reusable: bool

    @property
    def isp_vac(self) -> float:
        eps_norm = min(1.0, max(0.0, math.log(self.eps / 8.0) / math.log(15.0)))
        return ISP_BASE[self.propellant] * (0.91 + 0.13 * eps_norm)

    def eta_p(self, p_amb: float) -> float:
        loss = min(0.72, max(0.0, (p_amb / 101325.0) * (0.045 + 0.0072 * self.eps)))
        return max(0.20, 1.0 - loss)


@dataclass
class Vehicle:
    stages: list
    fairing_mass_t: float
    fairing_d_m: float
    fairing_l_m: float
    fairing_max_q_pa: float
    other_dry_t: float  # ASSUMPTION: blueprint dry mass not explained by stages+fairing; rides on the upper stack


def load_vehicle(bp_path: str | None = None, max_q_override: float | None = None) -> Vehicle:
    bp_path = bp_path or os.path.join(ROOT, "data", "telemetry_compact.json")
    with open(bp_path) as f:
        tel = json.load(f)
    bp = tel["blueprints"]["bp_starter_lifter_mk1"]
    stages = [
        Stage(s["name"], s["dry_mass_t"], s["propellant_mass_t"], s["engine_count"],
              s["thrust_per_engine_kn"], s["nozzle_expansion_ratio"], s["propellant"], s["reusable"])
        for s in bp["stages"]
    ]
    fr = bp["fairing"]
    other = bp["dry_mass_t"] - sum(s.dry_t for s in stages) - fr["mass_t"]
    return Vehicle(stages, fr["mass_t"], fr["diameter_m"], fr["length_m"],
                   max_q_override or fr["max_q_pa"], max(0.0, other))


@dataclass
class Site:
    lat_deg: float = 5.236
    elevation_m: float = 14.0
    min_az: float = 30.0
    max_az: float = 120.0
    wind_shear_ms: float = 0.0


def load_site() -> Site:
    p = os.path.join(ROOT, "data", "telemetry_compact.json")
    try:
        with open(p) as f:
            hs = json.load(f)["home_spaceport"]
        return Site(hs["lat_deg"], hs.get("elevation_m", 0.0), hs["min_azimuth_deg"], hs["max_azimuth_deg"],
                    (hs.get("weather") or {}).get("wind_shear_ms", 0.0))
    except Exception:
        return Site()


# ---------------------------------------------------------------- atmosphere & aero
def atmosphere(h_asl: float, atm_disp: float):
    if h_asl >= ATM_TOP:
        return 0.0, 0.0, max(180.0, math.sqrt(GAMMA_R * 190.0))
    h_eff = (1.04 if h_asl < 12_000.0 else 0.90) * H_SCALE
    tau = min(1.0, max(0.0, (ATM_TOP - h_asl) / 6000.0))
    ex = math.exp(-h_asl / h_eff) * tau * atm_disp
    temp = max(190.0, TEMP0 - 0.0055 * min(h_asl, 12_000.0))
    return RHO0 * ex, P0 * ex, max(180.0, math.sqrt(GAMMA_R * temp))


def wind(h_asl: float, live_shear: float, wind_disp: float) -> float:
    peak, width, amp = JET
    z = (h_asl - peak) / width
    if live_shear != 0.0:
        sign = -1.0 if wind_disp < -0.15 else 1.0
        upper_fade = min(1.0, max(0.0, (ATM_TOP - h_asl) / 35_000.0))
        return sign * live_shear * (0.32 + 0.68 * math.exp(-0.5 * z * z)) * upper_fade * (1.0 + 0.10 * wind_disp)
    return wind_disp * amp * math.exp(-0.5 * z * z)


def drag_cd(mach: float, faired: bool, fineness: float) -> float:
    cd_base = min(0.34, max(0.14, 0.34 / math.sqrt(fineness)))
    cd_trans = 0.28 * math.exp(-((mach - 1.05) / 0.32) ** 2)
    cd_sup = 0.13 / math.sqrt(max(0.3, mach * mach - 0.85)) if mach > 1.25 else 0.0
    return (cd_base + cd_trans + cd_sup) * (1.0 if faired else 2.75)


def orbit_elements(r: float, v_r: float, v_t: float):
    energy = 0.5 * (v_r * v_r + v_t * v_t) - MU / r
    h = r * v_t
    e = math.sqrt(max(0.0, 1.0 + 2.0 * energy * h * h / (MU * MU)))
    if energy < 0:
        a = -MU / (2.0 * energy)
        return a * (1 + e) - R_E, a * (1 - e) - R_E, e
    return float("inf"), (h * h / MU) / (1 + e) - R_E, e


# ---------------------------------------------------------------- simulation
@dataclass
class Result:
    outcome: str
    t: float
    reason: str = ""
    apo_km: float = 0.0
    peri_km: float = 0.0
    ecc: float = 0.0
    max_q_pa: float = 0.0
    max_q_alt_km: float = 0.0
    max_qaoa: float = 0.0
    max_g: float = 0.0
    s1_fuel_at_sep_t: float | None = None
    sep_alt_km: float | None = None
    sep_downrange_km: float | None = None
    sep_speed_ms: float | None = None
    fairing_jettison_alt_km: float | None = None
    final_mass_t: float = 0.0
    s2_fuel_left_t: float = 0.0
    events: list = field(default_factory=list)


def simulate(step_fn, vehicle: Vehicle, site: Site, az_deg: float | None = None, payload_t: float = 0.0,
             fuel_fraction: float = 1.0, seed: int | None = None, wind_shear: float | None = None,
             target_alt_m: float = PARKING_ALT, t_max: float = 3000.0, trace: list | None = None) -> Result:
    if az_deg is not None and not (site.min_az <= az_deg <= site.max_az):
        return Result("bad_request", 0.0, f"azimuth {az_deg} outside corridor [{site.min_az}, {site.max_az}]")
    lat = math.radians(site.lat_deg)
    v_rot = 465.1 * math.cos(lat) * (math.sin(math.radians(az_deg)) if az_deg is not None else 1.0)
    if seed is None:
        atm_disp, thrust_disp, wind_disp = 1.0, 1.0, 0.0
    else:
        rng = random.Random(seed)  # NOTE: server RNG differs; this only samples the same ranges
        atm_disp, thrust_disp, wind_disp = rng.uniform(0.985, 1.015), rng.uniform(0.990, 1.010), rng.uniform(-1, 1)
    shear = site.wind_shear_ms if wind_shear is None else wind_shear

    stages = vehicle.stages
    ff = min(1.0, max(0.05, fuel_fraction))
    fuel = [s.prop_t * ff for s in stages]
    stage_idx = 0
    fairing = True
    target_alt = max(target_alt_m, ATM_TOP + 35_000.0)
    fineness_faired = min(12.0, max(1.5, vehicle.fairing_l_m / vehicle.fairing_d_m))
    a_ref_faired = math.pi * (max(1.0, vehicle.fairing_d_m) / 2) ** 2
    max_q_limit = vehicle.fairing_max_q_pa

    def stack_mass():
        m = vehicle.other_dry_t + payload_t + (vehicle.fairing_mass_t if fairing else 0.0)
        for i in range(stage_idx, len(stages)):
            m += stages[i].dry_t + fuel[i]
        return m

    r, theta, v_r, v_t = R_E, 0.0, 0.0, v_rot
    t = 0.0
    mem: dict = {}
    res = Result("timeout", 0.0)
    settled = 0
    lifted = False

    def derivs(state, F, pitch_rad, m_t):
        rr, _th, vr, vt = state
        alt = rr - R_E
        h_asl = max(0.0, alt) + max(0.0, site.elevation_m)
        rho, p_amb, a_snd = atmosphere(h_asl, atm_disp)
        v_air_t = vt - v_rot * (rr / R_E) - wind(h_asl, shear, wind_disp)
        v_air = math.hypot(vr, v_air_t)
        if fairing:
            cd, aref = drag_cd(v_air / a_snd, True, fineness_faired), a_ref_faired
        else:
            cd, aref = drag_cd(v_air / a_snd, False, 2.8), 16.0
        m = m_t * 1000.0
        D = 0.5 * rho * v_air * v_air * cd * aref
        d_r = -D * vr / v_air if v_air > 1e-9 else 0.0
        d_t = -D * v_air_t / v_air if v_air > 1e-9 else 0.0
        f_r, f_t = F * math.sin(pitch_rad), F * math.cos(pitch_rad)
        return (vr, vt / rr - v_rot / R_E,
                (f_r + d_r) / m - MU / (rr * rr) + vt * vt / rr,
                (f_t + d_t) / m - (vr * vt) / rr)

    while t < t_max:
        stg = stages[stage_idx]
        alt = r - R_E
        h_asl = max(0.0, alt) + max(0.0, site.elevation_m)
        rho, p_amb, a_snd = atmosphere(h_asl, atm_disp)
        w = wind(h_asl, shear, wind_disp)
        v_air_t = v_t - v_rot * (r / R_E) - w
        v_air = math.hypot(v_r, v_air_t)
        q = 0.5 * rho * v_air * v_air
        apo, peri, ecc = orbit_elements(r, v_r, v_t)
        eta = stg.eta_p(p_amb)
        f_max_kn = stg.engines * stg.f_vac_engine_kn * eta * thrust_disp
        isp_eff = stg.isp_vac * eta
        m_t = stack_mass()
        g_local = MU / (r * r)
        fpa = math.atan2(v_r, v_air_t) if v_air > 15.0 else math.pi / 2

        telem = {
            "phase": "ascent", "body_id": "earth", "t": t, "alt_m": alt, "r_m": r, "body_radius_m": R_E,
            "downrange_m": theta * R_E, "pad_error_m": abs(theta * R_E),
            "v_radial_ms": v_r, "v_tangential_ms": v_t, "v_rel_tangential_ms": v_t - v_rot * (r / R_E),
            "v_surface_ms": math.hypot(v_r, v_t - v_rot * (r / R_E)), "v_air_ms": v_air, "wind_shear_ms": shear,
            "orbital_speed_ms": math.hypot(v_r, v_t), "speed_ms": math.hypot(v_r, v_t),
            "apoapsis_m": apo, "periapsis_m": peri, "target_alt_m": target_alt,
            "target_orb_vel_ms": math.sqrt(MU / (R_E + target_alt)), "escape_vel_ms": math.sqrt(2 * MU / r),
            "rot_vel_ms": v_rot, "body_g_ms2": G0, "gravity_ms2": G0, "local_g_ms2": g_local,
            "mach": v_air / a_snd, "dyn_pressure_pa": q, "max_q_limit_pa": max_q_limit,
            "aoa_deg": 0.0, "atm_pressure_pa": p_amb, "heat_flux_wm2": 0.0, "g_load": 0.0,
            "mass_t": m_t, "stage_idx": stage_idx, "stage_fuel_t": fuel[stage_idx],
            "engine_count": stg.engines, "single_engine_thrust_kn": stg.f_vac_engine_kn * eta,
            "min_throttle": 0.32, "max_thrust_kn": f_max_kn, "isp_eff_s": isp_eff, "nozzle_eps": stg.eps,
            "max_accel_ms2": f_max_kn * 1000.0 / (m_t * 1000.0),
            "twr_local": f_max_kn * 1000.0 / (m_t * 1000.0 * g_local),
            "stopping_dist_m": 0.0, "fairing_attached": fairing,
        }
        try:
            cmd = step_fn(telem, mem) or {}
        except Exception as exc:  # runtime script error -> charged failure on the server
            res.outcome, res.reason = "script_error", f"{type(exc).__name__}: {exc}"
            break

        # --- discrete commands
        if cmd.get("fairing_jettison") and fairing:
            fairing = False
            res.fairing_jettison_alt_km = alt / 1000
            res.events.append(f"t={t:.1f} fairing jettison at {alt/1000:.1f} km (q={q:.0f} Pa)")
            if rho > 0.0:
                max_q_limit = 14_000.0
        if cmd.get("stage_sep") and stage_idx < len(stages) - 1:
            res.s1_fuel_at_sep_t = fuel[stage_idx]
            res.sep_alt_km, res.sep_downrange_km = alt / 1000, theta * R_E / 1000
            res.sep_speed_ms = math.hypot(v_r, v_t)
            res.events.append(f"t={t:.1f} stage_sep at {alt/1000:.1f} km, {theta*R_E/1000:.0f} km downrange, "
                              f"v={res.sep_speed_ms:.0f} m/s, S1 fuel left {fuel[stage_idx]:.1f} t")
            stage_idx += 1
            stg = stages[stage_idx]
            eta = stg.eta_p(p_amb)
            f_max_kn = stg.engines * stg.f_vac_engine_kn * eta * thrust_disp
            isp_eff = stg.isp_vac * eta
            m_t = stack_mass()

        throttle = float(cmd.get("throttle", 0.0) or 0.0)
        if throttle > 0.0:
            throttle = min(1.0, max(0.32, throttle))
        active = int(cmd.get("active_engines", stg.engines) or stg.engines)
        active = min(stg.engines, max(1, active))
        pitch_deg = min(90.0, max(-90.0, float(cmd.get("pitch_deg", 90.0))))
        pitch = math.radians(pitch_deg)
        if fuel[stage_idx] <= 0.0:
            throttle = 0.0  # ASSUMPTION: no automatic staging; dry stage simply produces no thrust
        F = f_max_kn * 1000.0 * throttle * (active / stg.engines)
        mdot_t = F / (isp_eff * G0) / 1000.0 if F > 0 else 0.0

        # --- structural / aero checks for this step
        aoa = min(math.pi, abs(pitch - fpa)) if v_air > 40.0 else 0.0
        qaoa = q * math.sin(aoa)
        D = q * (drag_cd(v_air / a_snd, fairing, fineness_faired if fairing else 2.8)) * (a_ref_faired if fairing else 16.0)
        ax = (F * math.cos(pitch) - D * (v_air_t / v_air if v_air > 1e-9 else 0)) / (m_t * 1000)
        ar = (F * math.sin(pitch) - D * (v_r / v_air if v_air > 1e-9 else 0)) / (m_t * 1000)
        g_load = math.hypot(ax, ar) / G0  # ASSUMPTION: sensed (non-gravitational) acceleration
        if q > res.max_q_pa:
            res.max_q_pa, res.max_q_alt_km = q, alt / 1000
        res.max_qaoa = max(res.max_qaoa, qaoa if q > 5000 else 0.0)
        res.max_g = max(res.max_g, g_load)
        if q > max_q_limit:
            res.outcome, res.reason = "rud", f"max-Q exceeded: {q:.0f} Pa > {max_q_limit:.0f} Pa at {alt/1000:.1f} km"
            break
        if q > 5000.0 and qaoa > 0.30 * max_q_limit:
            res.outcome, res.reason = "rud", f"aero load Q*sin(aoa)={qaoa:.0f} Pa (aoa {math.degrees(aoa):.1f} deg) at {alt/1000:.1f} km"
            break
        if not fairing and rho > 0:
            qdot = K_SG * math.sqrt(rho / 1.5) * v_air ** 3
            if qdot > 280_000.0:
                res.outcome, res.reason = "rud", f"unfaired heating {qdot:.0f} W/m^2"
                break
        if g_load > 13.0:
            res.outcome, res.reason = "rud", f"axial load {g_load:.1f} g"
            break

        # --- success / auto-SECO check (before integrating this step)
        in_envelope = peri >= MIN_SAFE_PERI and ecc < 0.22 and apo < 4 * target_alt
        if in_envelope:
            if throttle < 0.01:
                res.outcome, res.reason = "success", "orbit achieved (engines off)"
                break
            settled += 1
            if settled >= 4:
                res.outcome, res.reason = "success", "orbit achieved (auto-SECO)"
                break
        else:
            settled = 0

        if trace is not None:
            trace.append({"t": t, "alt_km": alt / 1000, "downrange_km": theta * R_E / 1000, "v_r": v_r, "v_t": v_t,
                          "v_air": v_air, "mach": v_air / a_snd, "q_pa": q, "aoa_deg": math.degrees(aoa),
                          "pitch_deg": pitch_deg, "fpa_deg": math.degrees(fpa), "throttle": throttle,
                          "stage": stage_idx, "fuel_t": fuel[stage_idx], "mass_t": m_t, "g_load": g_load,
                          "apo_km": apo / 1000 if apo != float("inf") else -1, "peri_km": peri / 1000})

        # --- RK4 integrate (command held constant over dt; mass decreases linearly)
        s0 = (r, theta, v_r, v_t)
        m0 = m_t

        def add(s, k, h):
            return tuple(si + h * ki for si, ki in zip(s, k))
        k1 = derivs(s0, F, pitch, m0)
        k2 = derivs(add(s0, k1, DT / 2), F, pitch, m0 - mdot_t * DT / 2)
        k3 = derivs(add(s0, k2, DT / 2), F, pitch, m0 - mdot_t * DT / 2)
        k4 = derivs(add(s0, k3, DT), F, pitch, m0 - mdot_t * DT)
        r, theta, v_r, v_t = (s0[i] + DT / 6 * (k1[i] + 2 * k2[i] + 2 * k3[i] + k4[i]) for i in range(4))
        fuel[stage_idx] = max(0.0, fuel[stage_idx] - mdot_t * DT)
        t += DT

        if r < R_E:
            if not lifted:  # held down on the pad until thrust exceeds weight (ASSUMPTION)
                r, v_r = R_E, max(0.0, v_r)
                theta, v_t = 0.0, v_rot
            else:
                res.outcome, res.reason = "crash", f"impact at t={t:.1f}s, {theta*R_E/1000:.1f} km downrange"
                break
        elif r - R_E > 50.0:
            lifted = True
        if all(f <= 0.0 for f in fuel[stage_idx:]) and stage_idx == len(stages) - 1 and v_r < 0 and r - R_E < MIN_SAFE_PERI:
            res.outcome, res.reason = "fuel_exhausted", f"upper stage dry and falling at {(r-R_E)/1000:.1f} km"
            break

    res.t = t
    apo, peri, ecc = orbit_elements(r, v_r, v_t)
    res.apo_km = apo / 1000 if apo != float("inf") else float("inf")
    res.peri_km, res.ecc = peri / 1000, ecc
    res.final_mass_t = stack_mass()
    res.s2_fuel_left_t = fuel[-1]
    if res.outcome == "timeout":
        res.reason = f"no orbit after {t_max:.0f}s"
    return res


def print_result(res: Result, label: str = "") -> None:
    ok = res.outcome == "success"
    print(f"{'✔' if ok else '✘'} {label}{res.outcome.upper()} at t={res.t:.1f}s — {res.reason}")
    print(f"  orbit: apo {res.apo_km:.1f} km, peri {res.peri_km:.1f} km, e={res.ecc:.4f}")
    print(f"  max-Q {res.max_q_pa:.0f} Pa at {res.max_q_alt_km:.1f} km | max Q·sin(aoa) {res.max_qaoa:.0f} Pa | max {res.max_g:.2f} g")
    print(f"  upper-stage fuel left {res.s2_fuel_left_t:.2f} t | final mass {res.final_mass_t:.2f} t")
    for ev in res.events:
        print("  " + ev)


def main() -> None:
    site = load_site()
    ap = argparse.ArgumentParser(description="Local Space Race ascent stand")
    ap.add_argument("script", help="path to a `def step(telem, mem)` flight program")
    ap.add_argument("--az", type=float, default=None, help="launch azimuth (deg); default due-East assist like the stand")
    ap.add_argument("--wind", type=float, default=None, help=f"wind shear m/s (default home live value {site.wind_shear_ms})")
    ap.add_argument("--payload", type=float, default=0.0, help="payload mass t")
    ap.add_argument("--fuel-fraction", type=float, default=1.0)
    ap.add_argument("--target-alt-km", type=float, default=PARKING_ALT / 1000)
    ap.add_argument("--max-q", type=float, default=None, help="override fairing max-Q limit (Pa); docs say 52000 default, blueprint says 54000")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--sweep", type=int, default=0, help="run N seeded dispersion cases")
    ap.add_argument("--csv", help="write trajectory CSV")
    args = ap.parse_args()

    vehicle = load_vehicle(max_q_override=args.max_q)
    step_fn = load_step_function(args.script)
    common = dict(az_deg=args.az, payload_t=args.payload, fuel_fraction=args.fuel_fraction,
                  wind_shear=args.wind, target_alt_m=args.target_alt_km * 1000)

    if args.sweep:
        outcomes: dict = {}
        worst_q, min_fuel = 0.0, float("inf")
        for s in range(1, args.sweep + 1):
            r = simulate(load_step_function(args.script), vehicle, site, seed=s, **common)
            outcomes.setdefault(r.outcome, []).append(s)
            worst_q = max(worst_q, r.max_q_pa)
            if r.outcome == "success":
                min_fuel = min(min_fuel, r.s2_fuel_left_t)
            else:
                print(f"  seed {s}: {r.outcome} — {r.reason}")
        print(f"sweep of {args.sweep}: " + ", ".join(f"{k}={len(v)}" for k, v in outcomes.items()))
        print(f"  worst max-Q {worst_q:.0f} Pa | min upper-stage fuel left on success {min_fuel:.2f} t")
        return

    trace: list = [] if args.csv else None
    res = simulate(step_fn, vehicle, site, seed=args.seed, trace=trace, **common)
    print_result(res)
    if args.csv and trace:
        with open(args.csv, "w", newline="") as f:
            wr = csv.DictWriter(f, fieldnames=list(trace[0].keys()))
            wr.writeheader()
            wr.writerows(trace)
        print(f"  trajectory -> {args.csv} ({len(trace)} rows)")


if __name__ == "__main__":
    main()
