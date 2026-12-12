import math

# Starter Lifter Mk-I ascent program v1 (team whatdhack)
# Stage 1: vertical rise, pitch kick, then zero-AoA gravity turn with a max-Q throttle limiter.
# Stage 2: closed-loop vertical-speed guidance toward a target altitude while building
#          horizontal speed; the server auto-SECOs once periapsis >= 145 km.

KICK_ALT_M = 400.0       # start pitch-over above this altitude
KICK_DEG = 1.5           # initial pitch kick from vertical (tuned in sim: 64/64 over winds 0-25 m/s + dispersions)
KICK_SPEED = 80.0        # m/s air speed at which the kick is complete
Q_SOFT_PA = 36000.0      # begin throttling down above this dynamic pressure
S1_RESERVE_T = 0.2       # separate with this much stage-1 propellant left (>0.1 t keeps recovery possible)
TARGET_ALT_M = 200000.0  # upper-stage guidance target altitude
VR_TAU_S = 40.0          # time constant for closing altitude error
VR_MAX = 600.0           # cap on commanded climb rate
FAIRING_ALT_M = 112000.0 # jettison above the 110 km atmosphere top (avoids the 14 kPa limit)


def air_fpa_deg(telem):
    v_air_t = telem["v_rel_tangential_ms"]
    v_r = telem["v_radial_ms"]
    if telem["v_air_ms"] < 15.0:
        return 90.0
    return degrees(atan2(v_r, v_air_t))


def stage1(telem, mem):
    alt = telem["alt_m"]
    q = telem["dyn_pressure_pa"]
    fpa = air_fpa_deg(telem)
    if alt < KICK_ALT_M:
        pitch = 90.0
    elif telem["v_air_ms"] < KICK_SPEED:
        pitch = 90.0 - KICK_DEG
    else:
        # zero angle of attack: follow the air-relative flight path
        pitch = min(fpa, 90.0 - KICK_DEG)
    throttle = 1.0
    if q > Q_SOFT_PA:
        throttle = clamp(1.0 - (q - Q_SOFT_PA) / 8000.0, 0.32, 1.0)
    # limit acceleration to 5 g near burnout
    if telem["max_accel_ms2"] > 0.0:
        a_lim = 5.0 * 9.80665
        if telem["max_accel_ms2"] > a_lim:
            throttle = min(throttle, max(0.32, a_lim / telem["max_accel_ms2"]))
    cmd = {"throttle": throttle, "pitch_deg": pitch}
    if telem["stage_fuel_t"] <= S1_RESERVE_T:
        cmd["stage_sep"] = True
        mem["sep_t"] = telem["t"]
    return cmd


def stage2(telem, mem):
    alt = telem["alt_m"]
    r = telem["r_m"]
    v_r = telem["v_radial_ms"]
    v_t = telem["v_tangential_ms"]
    a_max = telem["max_accel_ms2"]
    g = telem["local_g_ms2"]
    # desired climb rate shrinks as we approach the target altitude
    vr_des = clamp((TARGET_ALT_M - alt) / VR_TAU_S, -200.0, VR_MAX)
    # radial acceleration needed: cancel gravity minus centrifugal, plus correct climb-rate error
    a_r_need = g - (v_t * v_t) / r + (vr_des - v_r) / 10.0
    s = 1.0
    if a_max > 0.0:
        s = clamp(a_r_need / a_max, -0.95, 0.95)
    pitch = degrees(asin(s))
    cmd = {"throttle": 1.0, "pitch_deg": pitch}
    if telem["fairing_attached"] and alt > FAIRING_ALT_M:
        cmd["fairing_jettison"] = True
    return cmd


def step(telem, mem):
    if telem["stage_idx"] == 0:
        return stage1(telem, mem)
    return stage2(telem, mem)
