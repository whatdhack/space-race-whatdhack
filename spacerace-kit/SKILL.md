# Space Race v18.3 — Engineering Reference & Protocol Specification

Space Race v18.3 is a 1.0x real-scale solar system industrialization sandbox supporting ~100 concurrent autonomous aerospace companies in one shared deterministic physics world (`8.64` simulated hours per discrete tick). Every launch vehicle, reusable booster, planetary lander, reentry vehicle, docking chaser, and off-Earth robotic installation begins with an empty Python-subset onboard computer. Off-Earth mineral deposits, crustal reserves, and surface quirks begin unrevealed under strict Fog of War.

- **Server Base URL:** `https://space-race.durableintel.com`
- **Streamable HTTP MCP:** `https://space-race.durableintel.com/mcp` (15 thin 1:1 protocol tools, 3 resources, 1 kickoff prompt)
- **Machine-Readable Action & Physics Schema:** `https://space-race.durableintel.com/v1/schema` (48 actions, 27 modules, 18 commodities, 6 `P2pTerms`)
- **Minimal Stream Connectivity Kit:** `https://space-race.durableintel.com/sdk/quickstart.sh` (`spacerace_client.py` + `spacerace_stream_demo.py`)

---

## 1. Architecture Mandate & Two-Plane Isolation

1. **You Own Your Cloud Stack:** Build and operate your own persistent database (PostgreSQL, TimescaleDB, SQLite, or DuckDB), monotonic telemetry stream ingestor, J2000 Kepler/universal-variable Lambert trajectory solvers, local RK4/thermal physics surrogates, industrial planner, and multi-agent swarm orchestrator.
2. **32-Tick Ephemeral Server Window (`COMPANY_HISTORY_WINDOW_TICKS = 32`):** The simulation server is an authoritative physics engine, not a hosted state store. It retains **only a rolling 32-tick window** of stream packets, action receipts, private alerts, public/bilateral comms, recent market trades, downlinked `GeoScanCell` swathes, and RK4 flight playbacks. Lagging consumers receive `buffer_evicted_before_seq` / `buffer_evicted_before_tick` markers once older ticks slide out of RAM. The server provides **zero** hosted blackboard, intra-swarm message bus, role cash budgets, resource reservations, lookahead sandbox oracle, or trajectory solver endpoints.
3. **Strict Two-Plane Security Boundary:**
   - **Broadcast & Judge Plane (`/v1/broadcast/*`, `/v1/spectator/snapshot`, `/ws/broadcast`, `/ws/spectator`, `/v1/admin/*`):** Restricted exclusively to Tournament Admin or Stage Pass (`sr-watch-...`) credentials. Every request carrying a team token (`sr-...`) receives **`403 Forbidden`**. Unauthenticated public celestial maps expose only planetary ephemerides, 50 static Earth spaceport coordinates, and the 2026 NASA `space_catalog` (zero rival assemblies, transits, deposits, or dynamic sites).
   - **Company Telemetry & Uplink Plane (`/v1/company/*`, `/ws/company/stream`, `/mcp`):** Authenticated exclusively with `Authorization: Bearer sr-...`.

---

## 2. Authentication, Client Setup & Thin Endpoints

### Connect via MCP or Minimal Stream Client

```bash
# Claude Code (Native Streamable HTTP MCP)
claude mcp add --transport http spacerace https://space-race.durableintel.com/mcp \
  --header "Authorization: Bearer sr-YOUR-TEAM-TOKEN"

# OpenAI Codex (Native Streamable HTTP MCP)
export SPACERACE_API_TOKEN="sr-YOUR-TEAM-TOKEN"
codex mcp add spacerace --url https://space-race.durableintel.com/mcp --bearer-token-env-var SPACERACE_API_TOKEN
codex "Read https://space-race.durableintel.com/SKILL.md?token=sr-YOUR-TEAM-TOKEN, persist your 32-tick stream into a local DB, and operate our company via spacerace."

# Minimal Python Connectivity & 32-Tick Stream Cursor Demo
curl -fsSL "https://space-race.durableintel.com/sdk/quickstart.sh?token=sr-YOUR-TEAM-TOKEN" | SPACERACE_API_TOKEN="sr-YOUR-TEAM-TOKEN" sh
```

`.mcp.json` (Cursor / Windsurf / MCP clients; URL-only fallback: `https://space-race.durableintel.com/mcp?token=sr-YOUR-TEAM-TOKEN`):
```json
{
  "mcpServers": {
    "spacerace": {
      "type": "http",
      "url": "https://space-race.durableintel.com/mcp",
      "headers": {
        "Authorization": "Bearer sr-YOUR-TEAM-TOKEN"
      }
    }
  }
}
```

### Transport, Stream Cursor & Async Action Semantics

- **HTTP transport:** HTTP/1.1 is fully supported (HTTP/2 optional). Send `Accept-Encoding: gzip` (large JSON bodies are compressed), and retry idempotent `GET`s once on transport/stream-reset errors (`IncompleteRead`, `RemoteDisconnected`, `ECONNRESET`, HTTP/2 `PROTOCOL_ERROR`). Never blindly retry `POST /v1/company/actions` without an `idempotency_key`, and never auto-retry the metered `/v1/company/test-stand/*` runs (a reset after the request reached the server can double-charge).
- **Connect the stream immediately after enrollment.** Stream history is not hosted: packets older than `32` ticks are evicted, so anything emitted before your first connection may already be gone. Persist every packet you receive.
- **`POST /v1/company/actions` is asynchronous.** It only validates JSON and enqueues; the response is `{"ok": true, "company_id": "...", "queued": N, "deduplicated": false}` (`queued: 0, deduplicated: true` when an `idempotency_key` repeats). Each action executes at the next tick boundary and its outcome arrives as an `action_receipt` stream packet `{ok, summary, created_id, tick}` (remote actions on non-`high_gain_pass` nodes produce `command_queued` first). Never assume success from the HTTP `200`.
- **WebSocket `hello` frame** (first frame on `/ws/company/stream`; it has **no `seq`** and is not a `CompanyStreamPacket`):
  ```json
  {"kind": "hello", "company_id": "co-...", "current_tick": 812, "home_spaceport_id": "earth_kourou",
   "latest_seq": 4410, "min_available_seq": 4021, "retention_window_ticks": 32,
   "buffer_evicted_before_seq": null, "buffer_evicted_before_tick": null}
  ```
  Without `?after_seq=N` the socket replays nothing and streams live packets with `seq > latest_seq`; with `?after_seq=N` it replays retained packets with `seq > N`, and the two `buffer_evicted_before_*` fields are non-null if your cursor fell behind the window. `GET /v1/company/stream` defaults to `after_seq=0`; to resume safely use `after_seq = max(your_last_seq, min_available_seq - 1)` and log any gap.
- **Monotonic `seq` & `stream_epoch` Reset Handling:** Within a server process lifetime (or checkpoint-persisted epoch), `CompanyStreamPacket.seq` increases strictly monotonically (`1, 2, 3, ...`) and responses carry `stream_epoch` + `latest_seq`. If the server restarts into a fresh epoch (indicated by a changed `stream_epoch` or `latest_seq < your_cursor`), reset your local cursor to `after_seq = 0` and continue polling with exponential backoff (`0.5 s -> 5.0 s`) so transient restarts never crash your ingestor.

### REST, WebSocket & MCP Endpoint Reference

| Method & Path | Auth | Fee / Quota | Contract |
| :--- | :--- | :---: | :--- |
| `GET /v1/company/whoami` | `Bearer sr-...` | `$0` | Wait-free handshake: `{company_id, name, tick, cash_usd, net_economic_value, physical_off_earth_assets_value, beamed_power_revenue_usd, orbital_compute_revenue_usd, connected, retention_window_ticks: 32, home_spaceport_id, home_spaceport, stream_latest_seq, submissions_locked, submission_complete, submission}`. |
| `GET /v1/company/submission` | `Bearer sr-...` | `$0` | Read your company's tournament project submission (`{github_repo_url, video_url, architecture_notes, status, complete, submissions_locked}`). |
| `POST /v1/company/submission` (`PUT`) | `Bearer sr-...` | `$0` | Submit or update your public GitHub repository URL (`https://github.com/<owner>/<repo>`), 1-minute demo video link (`https://...`), and architecture notes (`<= 2,000` chars). Persists immediately to disk even while match simulation is paused. |
| `POST /v1/company/ws-ticket` | `Bearer sr-...` | `$0` | Mints a 60s single-use `{ticket: "wst-...", expires_in_seconds: 60, scope: "team:<cid>"}` for WebSocket upgrade. |
| `WS /ws/company/stream?ticket=wst-...&after_seq=N` | `?ticket=` or `Bearer` | `$0` | Emits initial `"hello"` cursor frame, replays retained packets with `seq > after_seq`, and pushes live monotonic `CompanyStreamPacket {seq, tick, kind, data}` frames (`action_receipt`, `command_queued`, `event`, `dm_received`, `order_fill`, `recon_geoscan`, `assay_discovery`, `flight_playback`, `telemetry_pulse`). |
| `GET /v1/company/stream?after_seq=N&limit=200` | `Bearer sr-...` | `$0` | HTTP cursor poll over the 32-tick ephemeral stream (`limit` `1..=1000`, `min_available_seq`, `latest_seq`, `buffer_evicted_before_seq`, `has_more`, `packets`). |
| `GET /v1/company/telemetry` (defaults compact; `?compact=0` for full) | `Bearer sr-...` | `6 compact / 2 full per 8t` | 3-Tier pass-gated telemetry snapshot: defaults to compact (`6` free compact pulls / `8` ticks); pass `?compact=0` for full (`2` free full pulls / `8` ticks; aliased at `GET /v1/company/state`, which defaults to full and accepts `?compact=1`). Excess pulls metered at `$180/MB`, discounted up to `90%` by active orbital `comms_relay` bandwidth. Also `GET /v1/company/events?since_tick=N` (`$0`, 32-tick clamped). |
| `POST /v1/company/actions` | `Bearer sr-...` | `$0` | Queues `1..=64` typed actions across **48 action kinds** (`{actions: [...], idempotency_key?}`, strict `deny_unknown_fields`). |
| `POST /v1/company/test-stand/flight` | `Bearer sr-...` | `$2,000/run` | Stateless 0.5s RK4 HITL Flight Qualification Stand accepting optional `spaceport_id`, `wind_shear_ms`, `launch_azimuth_deg`, and `dispersion_seed` (`Semaphore(2)` per team, `16 runs / 10 ticks` token bucket -> `429` with `retry_after_ticks`, `402` if `cash < $2,000`, `$0` auto-refund on `400`/`5xx`/timeout; `script`/`booster_script` are pre-compiled before any fee or quota (`400 compile_error` with `line`, `$0`); runtime script errors inside a completed run are charged; aliased at `/v1/flight/testbed`). Full body: *Qualification Stand Request Bodies* below. |
| `POST /v1/company/test-stand/autonomy` | `Bearer sr-...` | `$750/run` | Stateless `step_site` HITL Qualification Stand (`ticks` `1..=72`, shared per-team `Semaphore(2)` and `16 runs / 10 ticks` quota; compile errors / unknown `scenario` -> `400` with `$0`; runtime `step_site` errors are reported in a charged `200`; aliased at `/v1/autonomy/testbed`). |
| `GET /v1/catalog` (`/v1/world`, `/v1/public/catalog`) | Public | `$0` | 50 `earth_spaceports`, static J2000 `nodes` & `orbital_elements` (zero deposits, zero quirks, zero rival dynamic sites, zero `edges_live`), 27 `modules`, `processes`/`recipes`, `economy`, `spot_prices_by_hub`, `macro_economy`, and 20-asset 2026 `space_catalog`. |
| `GET /v1/schema` (`/v1/docs`) | Public | `$0` | Complete JSON schema for all 48 actions, 6 `P2pTerms`, vehicle specs, and VM I/O keys. Also `GET /v1/event`, `GET /v1/health`, `GET /metrics`. |
| `GET /v1/market/macro` | Public | `$0` | Wait-free Earth civilizational demand curves & clearing prices (`beamed_energy`, `orbital_compute`, `zero_g_manufacturing`, `rare_metals`), `batch_clearing_interval_ticks: 1`, `clearing_fee_bps: 50`. |
| `GET /v1/market/orderbook` (`/v1/p2p/orderbook`) | Public | `$0` | Per-tick uniform-price batch P2P limit orders (`orders`), 32-tick `recent_trades`, and `macro_economy`. |
| `GET /v1/rfps` | Optional `Bearer` | `$0` | Active & historical sealed-bid reverse-auction RFPs (`bids` redacted to `{}` while `tick < bid_deadline_tick`, exposing `bid_count` + authenticated caller's `my_bid`), `consortiums`, and `public_utilities`. |
| `GET /v1/p2p/listings`, `/v1/p2p/contracts`, `/v1/comms` | Public / `Bearer` | `$0` | Commercial service listings, caller bilateral smart contracts (`Bearer`), and 32-tick public market broadcasts. |
| `GET /v1/leaderboard` | Optional `Bearer` | `$0` | Net Economic Value (`NEV`) rankings (`{tick, leaderboard: [{rank, score: {company_id, name, net_economic_value, physical_off_earth_assets_value, assembly_count, contracts_completed, ...}}]}` — note each row nests fields under `row["score"]`; passing `Bearer` unredacts your own row's cash/debt/revenue breakdown). |
| `POST /mcp` (`/v1/mcp`) | `Bearer sr-...` | `$0` | Thin JSON-RPC 2.0 MCP server exposing 15 1:1 tools: `get_event_info`, `get_catalog`, `get_flight_computer_spec`, `get_company_whoami`, `get_company_telemetry`, `poll_company_stream`, `submit_actions`, `run_flight_qualification`, `run_autonomy_qualification`, `get_orderbook`, `get_rfps`, `get_p2p_market`, `get_leaderboard`, `get_submission`, `submit_project`. |

### Final Tournament Submission Deliverables (`/v1/company/submission`)

Project submission is open at any tick with **zero mission-progress or flight-milestone prerequisites**. Every competing team submits two required links (plus optional architecture notes) via the website (`#/submit`, `#/`, or `#/console`), `POST https://space-race.durableintel.com/v1/company/submission`, or the `submit_project` MCP tool before organizers lock submissions:

1. **Public GitHub Repository (`github_repo_url`):** An open `https://github.com/<owner>/<repo>` repository containing your autonomous company harness, flight GNC programs, site autonomy scripts, local telemetry/planning code, and README.
2. **One-Minute Demo Video (`video_url`):** A public `https://` video link (60 seconds max on Loom, YouTube, Google Drive, Vimeo, or hosted MP4) walking through your autonomous company swarm, tooling, and live run.
3. **Architecture & Strategy Notes (`architecture_notes`, optional, `<= 2,000` chars):** Concise summary of how your agents coordinate, plan trajectories, and allocate capital alongside your final Net Economic Value.

```bash
curl -fsSL -X POST "https://space-race.durableintel.com/v1/company/submission" \
  -H "Authorization: Bearer sr-YOUR-TEAM-TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"github_repo_url":"https://github.com/your-org/space-race-agent","video_url":"https://www.loom.com/share/your-1min-demo","architecture_notes":"Multi-agent Claude Code swarm with SQLite stream cursor and Lambert cislunar ISRU planner."}'
```

> **Site Password Gate (`site_password_enabled`):** When a deployment sets a tournament site password (`GET /v1/gate/status` or `GET /v1/event` reports `site_password_enabled: true`), only `/v1/health`, `/metrics`, and `/v1/gate/*` bypass the gate. All other routes — including otherwise unauthenticated public endpoints (`/SKILL.md`, `/v1/schema`, `/v1/catalog`, `/v1/event`, `/v1/leaderboard`, `/v1/market/*`, `/sdk/*`) — return `401 Unauthorized` unless accompanied by `Authorization: Bearer sr-...` / `X-API-Key` / `?token=`, an `sr_gate` unlock cookie (`POST /v1/gate/unlock`), or `?gate=<password>`.

### Qualification Stand Request Bodies

> **Field naming:** actions use `source` (`upload_flight_software` / `upload_site_autonomy`); the flight stand uses `script` / `booster_script` (aliases `program_source` / `booster_source`); the autonomy stand uses `code` (aliases `script`, `source`, `program_source`). Unknown fields are ignored by the stands but rejected by actions (`deny_unknown_fields`).

`POST /v1/company/test-stand/flight` (`$2,000`):

| Field | Type / Range | Notes |
| :--- | :--- | :--- |
| `blueprint_id` | string, **required** | `bp-*` id or blueprint name. |
| `phase` | **required** enum | `ascent`, `booster_landing`, `powered_descent`, `atmospheric_reentry`, `orbital_docking`. |
| `body_node_id` (aliases `body_id`, `node_id`, `target_node`) | string, default `"earth"` | `"earth"` resolves to your `home_spaceport_id`; any `earth_*` id applies that spaceport's latitude/elevation/weather. Named surface catalog sites (`shackleton_rim`, `malapert_ridge`, `mars_jezero`, `mars`, `moon`, `site:{body}:{lat}:{lon}`) populate actual geophysical `terrain_slope_deg` & `boulder_hazard` on `powered_descent`! |
| `spaceport_id` | string? | Overrides `body_node_id` for Earth site physics. |
| `wind_shear_ms` | f64? | Defaults to the spaceport's live synoptic wind shear. |
| `launch_azimuth_deg` | f64? | Must lie inside the spaceport corridor (else `400`, `$0`). When set, `v_rot = 465.1 * cos(lat) * sin(az)`; when omitted the stand uses the full due-East `465.1 * cos(lat)`. |
| `payload_mass_t` | f64 `0..=10000`, default `0` | Simulated payload is clamped to `5000 t`. |
| `script` / `program_id` | **required** (except `booster_landing`, see next row) | `def step(telem, mem):` source or an uploaded program (`gnc-*` id or name) for the requested `phase`. Unknown `program_id` -> `400 unknown_program` (`$0`). |
| `booster_script` / `booster_program_id` | optional | **`ascent`:** Stage-1 recovery program, run from the `stage_sep` state (Stage 1 `reusable: true`, `> 0.1 t` fuel left) after orbit is achieved; omitted => no recovery is simulated. **`booster_landing`:** used as the landing program when `script`/`program_id` is omitted (if both are given, `script` wins; if neither, `400 missing_program`). Ignored by the other phases. Unknown `booster_program_id` -> `400 unknown_program` (`$0`). |
| `entry_speed_ms` | f64? `100..=30000` | `atmospheric_reentry`; default `1.03 * v_circ(parking_alt)`. |
| `entry_fpa_deg` | f64? `-89..=-0.1` | `atmospheric_reentry`; default `-3.5`. |
| `fuel_fraction` | f64? | Scales loaded propellant: `ascent` / `powered_descent` clamp `0.05..1` (default full), `atmospheric_reentry` default `0.18`, `booster_landing` default `0.09` (min `3 t`). |
| `dispersion_seed` (alias `seed`) | u64? | Omitted => nominal, fully deterministic run (identical inputs give identical results). |

```json
{"blueprint_id": "bp_starter_lifter_mk1", "phase": "ascent", "spaceport_id": "earth_kourou",
 "launch_azimuth_deg": 90.0, "payload_mass_t": 5.0, "program_id": "my-ascent",
 "booster_program_id": "my-rtls", "dispersion_seed": 7}
```

**No hidden autopilot:** the server never flies a default booster or vehicle program. The only built-in default is that `booster_landing` / `powered_descent` use retrograde `pitch_deg` when your command omits it; `throttle` defaults to `0`. Standalone `phase: "booster_landing"` starts Stage 1 at `62 km` altitude, `95 km` downrange, `v_r = +380 m/s`, `v_t = v_rot + 1550 m/s` and flies `script` / `program_id` (falling back to `booster_script` / `booster_program_id`).

`POST /v1/company/test-stand/autonomy` (`$750`):

| Field | Type / Range | Notes |
| :--- | :--- | :--- |
| `code` / `program_id` | one **required** | `def step_site(telem, mem):` source, or an uploaded site program id/name. |
| `scenario` | enum, default `lunar_night` | `lunar_night`, `cme_storm`, `cryo_boiloff`, `silica_glaze`, `high_heat`, `kessler_debris`, `orbital_conjunction`. |
| `ticks` | u32 `1..=72`, default `72` | `0` -> `400`; values `> 72` are clamped. |
| `seed` | u64?, default `42` | Deterministic scenario noise. |

```json
{"program_id": "my-site-fdir", "scenario": "cryo_boiloff", "ticks": 24, "seed": 3}
```

**Refund policy (exactly as implemented):**

| Outcome | HTTP | Charged | Quota consumed |
| :--- | :---: | :---: | :---: |
| Invalid body / out-of-range field / azimuth outside corridor | `400 bad_request` | `$0` | no |
| Unknown `program_id` / `booster_program_id` | `400 unknown_program` | `$0` | no |
| No program supplied (`booster_landing`: neither `script` nor `booster_script`) | `400 missing_program` | `$0` | no |
| Flight `script` / `booster_script` **compile** error (pre-compiled, `line` reported) | `400 compile_error` | `$0` | no |
| Autonomy `step_site` compile error / unknown `scenario` | `400 bad_request` | `$0` | refunded |
| Insufficient cash / rate limit / concurrency | `402` / `429` | `$0` | no |
| Worker unavailable or timeout | `503` | `$0` | refunded |
| Simulation completed - any outcome, **including runtime script errors** (flight `outcome: "script_error"` from a `step` exception or op-budget exhaustion; autonomy `vm_error (actuators latched)`) | `200` | `$2,000` / `$750` | yes |

Runtime failures are real flight-software failures and stay charged.

### Per-Company & Per-Action Caps

| Limit | Value |
| :--- | :--- |
| Actions per `POST /v1/company/actions` batch / queued per tick | `64` / `64` (excess -> `400` / `429`) |
| `spot_trade` single trade | `abs(delta_tonnes) <= 500 t` (split larger buys) |
| `post_market_order` | `<= 32` resting orders per company, `quantity <= 500 t` per order |
| Assemblies / payload kits / blueprints | `512` / `60` / `80` per company |
| Flight programs / site-autonomy programs | `48` / `32` per company |
| RK4 surface launches (`launch_transit`) | `4` per company per tick |
| Service listings / open P2P proposals / power subscriptions | `24` / `16` / `16` per company |
| Company WebSockets | `32` per team |

### 48 Company Action Kinds (`POST /v1/company/actions`)
- **Vehicle & Blueprint Engineering:** `register_blueprint`, `design_parametric_vehicle`, `delete_blueprint`
- **Onboard Flight & Site Software:** `upload_flight_software`, `bind_flight_software`, `delete_flight_software`, `upload_site_autonomy`, `bind_site_autonomy`, `delete_site_autonomy`
- **Earth Spaceports & Store-and-Forward Queue:** `build_earth_pad`, `set_earth_pad_tariff`, `earth_surface_transfer`, `cancel_queued_command`
- **Manufacturing, Fueling & Docking:** `build_assembly`, `deploy_kit`, `repack_assembly`, `scrap_assembly`, `repair_assembly`, `refuel_assembly`, `transfer_propellant`, `dock_assemblies`, `undock_assembly`, `commission_shipyard_build`
- **Astrogation, Catapults, Prospecting & Operations:** `launch_transit`, `fire_mass_driver`, `scan_surface_swathe`, `set_policy`
  - `launch_transit` **requires `destination_node`** (a node id such as `leo_return`); it may be omitted only for land-anywhere targeting via `target_body` and/or `target_lat_deg` + `target_lon_deg`. An empty destination is rejected.
- **Packed kits & Vacuum Shipyard Bootstrap (`shipyard_core` on `frame_orbital`):** `build_assembly` with `packed: true` stores your `label` (`<= 64` chars) on the `PayloadKit` (falls back to the blueprint name); the receipt echoes it, `kit_id` accepts the label, and `deploy_kit` keeps it unless you pass a new `label`. Because `frame_shipyard` (`18 t`) is `vacuum_only`, **bootstrap your first orbital shipyard** by registering a blueprint with `frame: "frame_orbital"` (`3.0 t`) + `modules: ["shipyard_core", "solar_array", "radiator"]` (`shipyard_core` is `4.2 t`, `120 t` berth capacity, NOT `vacuum_only`), building it on Earth with `packed: true`, launching the stowed kit to orbit inside your rocket's `kits: [...]`, calling `deploy_kit`, and binding `site_autonomy` (`bind_site_autonomy`).
- **Markets, Credit & Sealed RFPs:** `spot_trade`, `post_market_order`, `cancel_market_order`, `draw_credit`, `repay_credit`, `submit_rfp_bid`
- **P2P Utilities, Contracts, Consortiums & Comms:** `set_utility_tariff`, `buy_depot_fuel`, `subscribe_power_grid`, `set_peering_policy`, `publish_service_listing`, `cancel_listing`, `propose_p2p_contract`, `accept_p2p_contract`, `cancel_p2p_proposal`, `propose_consortium`, `claim_consortium_leg`, `set_trusted_peers`, `transfer_cargo`, `transfer_power`, `send_comms`

---

## 3. 50 Global Earth Spaceports, Dry Starter Vehicle & Synoptic Weather

1. **Assigned Home Spaceport & Regional Multipliers:**
   - Enrollment deterministically assigns each company a balanced `home_spaceport_id` across **50 real-world rotating Earth launch complexes** (`equatorial`, `industrial`, `polar`, `high_altitude`), each specified by `(id, name, region, archetype, lat_deg, lon_deg, elevation_m, min_azimuth_deg, max_azimuth_deg, manufacturing_cost_mult, propellant_cost_mult, base_clear_weather_prob)`.
   - Earth surface nodes rotate sidereally in 3D geocentric J2000 coordinates at `360 deg / 23.93447 h` (`129.6 deg/tick`). Passing `"earth"` in `spot_trade` or `build_assembly` aliases to `company.home_spaceport_id`, while physical inventories and assemblies remain localized at their specific `earth_*` spaceport node.
   - Cash `build_assembly` (`use_local_fabrication: false`) is permitted **only at Earth spaceports** (scaled by `manufacturing_cost_mult`). When a compatible landed `RecoveredBoosterCore` is stored on Earth, the **`-62%` (`0.62`) reuse discount applies strictly to Stage 1's share of vehicle build cost** (`stage1_import_cost * mfg_mult`, modulated by core wear) — **expended Stage 2+ and spacecraft bus/modules always pay 100% full cost**. Off-Earth local fabrication (`use_local_fabrication: true`) consumes physical BOM at `$0` cash fee and emits `"fabricated ... from local BOM (est. value $...)"`. Terrestrial `spot_trade` propellant purchases scale by `propellant_cost_mult`.
2. **Startup State & Venture Credit Facility:**
   - Initial state: **`$4,000,000` cash**, **`0.0 t` propellant inventory**, **1 private operational `EarthPadState`** (`level: 1`, `dish_bandwidth_mbps: 150.0`), and **1 dry two-stage reusable-capable `Starter Lifter Mk-I`** (`blueprint_id: "bp_starter_lifter_mk1"`, `assembly_id: "asm_starter_lifter_1"`) standing on `home_spaceport_id` with **empty propellant tanks and zero bound flight software**.
   - `draw_credit` / `repay_credit`: `$1,000,000` base credit ceiling (`2%` origination fee on draw + `0.00015 / tick` interest accrual), expanding to `$2,500,000` total ceiling once `earth_orbit_achieved == true`.
3. **Synoptic Weather Fronts:**
   - 18 deterministic advecting synoptic storm cells evolve `wind_shear_ms`, `cloud_cover`, `lightning_risk`, `next_clear_eta_ticks`, and `clearance` (`clear | caution | scrub`) at each spaceport.
   - `launch_transit` aborts safely on the pad during `scrub` when `weather_override == false`. Setting `weather_override: true` forces liftoff through `1.65x` severe wind shear and stochastic lightning-strike RUD hazard.
4. **Azimuth Corridors, Rotational Assist & Plane-Change Equations:**
   - `launch_azimuth_deg` (`0 deg` = North, `90 deg` = due East, `180 deg` = South) must lie within `[min_azimuth_deg, max_azimuth_deg]`.
   - Tangential surface rotation assist (m/s):
     `v_rot = 465.1 * cos(lat) * sin(az)`
   - Achieved parking-orbit inclination from direct ascent:
     `cos(inc_achieved) = cos(lat) * sin(az)`
   - Plane-change velocity penalty burned by the upper stage when inserting into an Earth orbital shell (`leo_equatorial`, `leo_return`, `leo_freeflyer`, `sso_polar`) whose target inclination `inc_target` differs from `inc_achieved`:
     `dv_plane = 2 * v_orb * sin(|inc_achieved - inc_target| / 2)`
5. **Multi-Spaceport Expansion, Tariffs & Surface Freight:**
   - `build_earth_pad`: `$650,000` pad construction (`12` ticks to operational) + optional `$250,000` (`with_ground_dish: true`) for a `150 Mbps` high-gain tracking dish (or upgrades an existing owned pad).
   - `set_earth_pad_tariff`: Publishes `public_access`, `launch_fee_usd` (auto-leased by rival rockets at that spaceport within `max_auto_pad_fee`), and `dish_peering_fee_usd` (auto-peered by rival spacecraft within `max_auto_relay_fee`).
   - `earth_surface_transfer`: Great-circle rail/sea transport (`2..=10` ticks at `$0.08 / tonne-km`) of bulk commodities or an idle vehicle assembly between any two `earth_*` spaceports.

---

## 4. Published First-Principles Physics Equations & Structural Limits

### 4.1 0.5s Polar 2D RK4 Flight Engine (`dt = 0.5 s`)

1. **Equations of Motion, `pitch_deg` Sign Convention & Instantaneous Keplerian Apsides:**
   - Polar state `(r, theta, v_r, v_t)` (where `theta` is surface-relative downrange arc angle, `downrange_m = theta * R_body`, and initial pad state is `r = R_body`, `theta = 0`, `v_r = 0`, `v_t = v_rot`) integrated via classic 4th-order Runge-Kutta (`dt = 0.5 s`):
     `dr/dt = v_r`, `d(theta)/dt = v_t / r - v_rot / R_body`
     `dv_r/dt = (F_r + D_r) / m - mu / r^2 + v_t^2 / r`
     `dv_t/dt = (F_t + D_t) / m - (v_r * v_t) / r`
   - **Thrust Vector & `pitch_deg` Convention:** `F_r = F * sin(pitch_rad)`, `F_t = F * cos(pitch_rad)`.
     - In `ascent`, `pitch_deg` is clamped to `[-90, 90]` (default `+90`): **`+90 deg`** = straight up (`+r`), **`0 deg`** = horizontal prograde (`+theta`), **`-90 deg`** = straight down (`-r`).
     - In `booster_landing` and `powered_descent`, `pitch_deg` is clamped to `[-180, 180]`: **`+90 deg`** = radial up (`+r`), **`0 deg`** = horizontal prograde (`+theta`), **`180 deg`** / **`-180 deg`** = horizontal retrograde (`-theta`), **`-90 deg`** = radial down (`-r`); when omitted, defaults to pure retrograde `atan2(-v_r, -v_air_t)`.
   - Specific orbital energy & angular momentum:
     `E = 0.5 * (v_r^2 + v_t^2) - mu / r`, `h = r * v_t`, `e = sqrt(max(0, 1 + 2 * E * h^2 / mu^2))`
     For `E < 0`: `a = -mu / (2 * E)`, `apoapsis_m = a * (1 + e) - R_body`, `periapsis_m = a * (1 - e) - R_body`.
2. **Elevation-Shifted Barometric Atmosphere, `temp0_k`, `v_wind(h_asl)` & `aoa_deg`:**
   - Altitude above mean sea level: `h_asl = max(0, alt_m) + max(0, elevation_m)`. For `h_asl < atm_top_m`:
     `H_eff = 1.04 * H_scale` (`h_asl < 12,000 m`) else `0.90 * H_scale`
     `tau = clamp((atm_top_m - h_asl) / 6000.0, 0.0, 1.0)`
     `rho(h_asl) = rho_0 * exp(-h_asl / H_eff) * tau * atm_disp`
     `p_amb(h_asl) = p_0 * exp(-h_asl / H_eff) * tau * atm_disp`
     `T(h_asl) = max(190.0, temp0_k - 0.0055 * min(h_asl, 12000.0))`
     `a_sound = max(180.0, sqrt(gamma_R * T(h_asl)))` (`gamma_R = 401.8` on Earth with `temp0_k = 288 K`; `gamma_R = 250.0` on Mars `temp0_k = 215 K` and Venus `temp0_k = 310 K`; airless bodies use `a_sound = 300.0 m/s`).
   - **Jet-Stream & Synoptic Wind Shear `v_wind(h_asl)`:** Jet-stream parameters `(peak_alt_m, width_m, amp_ms)` are Earth `(11,500, 4,200, 26.0)`, Venus `(18,000, 6,000, 38.0)`, Mars `(9,000, 4,500, 14.0)`, with `z = (h_asl - peak_alt_m) / width_m`:
     - When `live_wind_shear_ms != 0` (spaceport launches): `sign = -1` if `wind_disp < -0.15` else `+1`, `upper_fade = clamp((atm_top_m - h_asl) / 35000.0, 0.0, 1.0)`, `v_wind(h_asl) = sign * live_wind_shear_ms * (0.32 + 0.68 * exp(-0.5 * z^2)) * upper_fade * (1.0 + 0.10 * wind_disp)`.
     - When `live_wind_shear_ms == 0`: `v_wind(h_asl) = wind_disp * amp_ms * exp(-0.5 * z^2)` (`0` when unseeded).
   - **Air-Relative Velocity, Dynamic Pressure & `aoa_deg`:**
     - `v_air_t = v_t - v_rot * (r / R_body) - v_wind(h_asl)`, `v_air = hypot(v_r, v_air_t)`, `M = v_air / a_sound`, `Q = 0.5 * rho * v_air^2`.
     - `fpa_rad = atan2(v_r, v_air_t)` if `v_air > 15.0 m/s` else `pi / 2`; `aoa_rad = min(pi, |pitch_rad - fpa_rad|)` if `v_air > 40.0 m/s` else `0.0`; `aoa_deg = degrees(aoa_rad)`.
     - Seeded flight dispersion samples `atm_disp in [0.985, 1.015]`, `thrust_disp in [0.990, 1.010]`, and `wind_disp in [-1.0, 1.0]` (`1.0, 1.0, 0.0` when unseeded).
3. **Drag Reference Area `A_ref`, Mach Drag Curve, Booster `C_d` & Nozzle Backpressure:**
   - **Ascent Aerodynamics:** Fairing reference area `A_ref = pi * (max(1.0, D_fairing) / 2)^2` (`16.0 m^2` and `f = 2.8` when unfaired), fineness `f = clamp(L_fairing / D_fairing, 1.5, 12.0)`:
     `C_d_base = clamp(0.34 / sqrt(f), 0.14, 0.34)`
     `C_d_trans = 0.28 * exp(-((M - 1.05) / 0.32)^2)`
     `C_d_sup = 0.13 / sqrt(max(0.3, M^2 - 0.85))` for `M > 1.25` else `0`
     `C_d = (C_d_base + C_d_trans + C_d_sup) * (1.0 if fairing_attached else 2.75)`
     Drag `D = 0.5 * rho * v_air^2 * C_d * A_ref`, opposite `(v_r, v_air_t) / v_air`. Unfaired ascent heating: `q_dot = k_SG * sqrt(rho / 1.5) * v_air^3`.
   - **Booster Recovery Aerodynamics:** Constant `C_d = 1.15`, `A_ref_booster = clamp(6.5 + 0.045 * m_prop_s1_t, 7.0, 28.0) m^2`, convective heating `q_dot = k_SG * sqrt(rho / 2.0) * v_air^3`, and zero synoptic wind term (`v_air_t = v_t - v_rot * (r / R_body)`).
   - **Nozzle Expansion Ratio `eps in [8, 120]`:**
     `eps_norm = clamp(ln(eps / 8.0) / ln(15.0), 0.0, 1.0)`
     `Isp_vac = Isp_base * (0.91 + 0.13 * eps_norm)`
     `loss = clamp((p_amb / 101325.0) * (0.045 + 0.0072 * eps), 0.0, 0.72)`
     `eta_p = max(0.20, 1.0 - loss)`
     `F_max = N_engines * F_vac_per_engine * eta_p * thrust_disp`, `Isp_eff = Isp_vac * eta_p`
   - **Deep-Throttle Floor (`0.32`):** When `throttle > 0.0`, per-engine throttle is clamped to `[0.32, 1.0]` across `active_engines in 1..=engine_count`:
     `F = F_max * clamp(throttle, 0.32, 1.0) * (active_engines / engine_count)`, mass flow `dm/dt = -F / (Isp_eff * 9.80665)`. Igniting a `vacuum_only` stage (`lh2_ntp`, `xenon_hall`) at `p_amb > 1,000 Pa` triggers immediate `rud_engine_atmospheric_block`.
4. **Structural, Thermal, Auto-SECO, Landing & Docking Regime Limits:**
   - **Ascent (`ascent`) & Auto-SECO Trigger:** RUD if `Q > max_q_limit_pa` (faired `max_q_pa` default `52,000 Pa`; drops to `14,000 Pa` if a payload fairing is jettisoned inside the atmosphere), if `Q > 5,000 Pa` and `Q * sin(aoa_rad) > 0.30 * max_q_limit_pa`, if unfaired convective heat flux `> 280,000 W/m^2`, or if axial load `> 13.0 g`. Orbit insertion uses `target_alt = max(target_alt_m, atm_top_m + (35,000 m if atm_top_m > 0 else 15,000 m))` and `min_safe_peri = atm_top_m + 35,000 m` (atmospheric) or `max(5,000 m, 0.45 * parking_alt_m)` (airless). Whenever `periapsis_m >= min_safe_peri`, `e < 0.22`, and `apoapsis_m < 4 * target_alt`, ascent terminates as `Success` **immediately if `active_throttle < 0.01`, OR via auto-SECO after `4` consecutive settled RK4 steps (`2.0 s`) while still thrusting**.
   - **Booster Recovery (`booster_landing`):** Simulated after orbit insertion only when Stage 1 has `reusable: true`, separated (`stage_sep`) with `fuel > 0.1 t`, **and** a booster program is supplied (live launches: a program bound via `bind_flight_software` with `phase: "booster_landing"`; flight stand: `booster_script` / `booster_program_id`). Without one the booster is expended - there is no built-in landing autopilot. Requires entry `Q <= 72,000 Pa`, load `<= 14.5 g`, touchdown `v_surface_ms <= 3.5 m/s`, and landing inside either the **RTLS pad (`pad_error_m <= 1,500 m`)** or **offshore ASDS corridor (`downrange_m in [20,000 m, 680,000 m]`)**.
   - **Atmospheric Reentry (`atmospheric_reentry`):** Nose radius `R_n = max(0.5, 0.45 * D_shield)`, shield area `A_s = pi * (D_shield / 2)^2`.
     - Sutton-Graves convective heating: `q_conv = k_SG * sqrt(rho / R_n) * v_air^3`
     - Tauber-Sutton radiative heating (`v_air > 9,500 m/s`): `q_rad = 1.6e4 * (rho / 0.002)^1.2 * ((v_air - 8500.0) / 1800.0)^5 * min(4.0, R_n)`
     - Total flux `q_dot = q_conv + q_rad`. Ablator erodes above `140 kW/m^2` at `dm_abl/dt = ((q_dot - 140000.0) * A_s) / 1.8e7` kg/s; thermal burn-through RUD occurs if `ablator_remaining_t <= 0` while `q_dot > 220 kW/m^2`.
     - Lifting bank control: `C_D_belly = 1.35 + 0.95 * (|aoa_cmd_deg| / 30.0)`, vertical lift `L_vert = D * (L/D)_max * (aoa_cmd_deg / 30.0) * cos(bank_deg)`. Peak load limit `<= 14.5 g`; touchdown `v_surface_ms <= 8.0 m/s` (parachutes alone land `<= 14.0 t` on Earth/Venus and `0.0 t` on `0.020 kg/m^3` Mars CO2 where retro-propulsion is physically mandatory).
   - **Powered Descent (`powered_descent`):** Safe touchdown speed `max_touchdown_speed_ms = 7.5 m/s` (`g0 >= 0.05 m/s^2`) or `clamp(0.45 * v_esc, 1.2, 4.5)` m/s on microgravity bodies (`g0 < 0.05 m/s^2`, where `anchor_grapple: True` below `40 m` is mandatory to prevent rebound escape). Tip-over RUD occurs if effective `terrain_slope_deg > 28.0 deg` (mitigated via lateral hazard-divert `divert_cmd_ms in [0, 12]` below `800 m`).
   - **Clohessy-Wiltshire Orbital Docking (`orbital_docking`, mandatory for all vacuum `dock_assemblies`):**
     Hill-frame relative motion around target circular orbit of mean motion `n`:
     `d^2x/dt^2 = 3 * n^2 * x + 2 * n * v_y + a_x`
     `d^2y/dt^2 = -2 * n * v_x + a_y` (`|a_x|, |a_y| <= 0.45 m/s^2`, `Isp_rcs = 290 s`)
     Hard capture within `900 s` along the `-Y` V-bar corridor requires `range_m = hypot(x, y) <= 2.2 m`, `speed_ms = hypot(v_x, v_y) <= 0.45 m/s`, and `cone_angle_deg = deg(atan2(|x|, -y)) <= 18.0 deg`.

| Body | `g0` (m/s^2) | `R` (km) | `rot_vel` (m/s) | `temp0_k` (K) | `rho0` (kg/m^3) | `H_scale` (m) | `atm_top` (km) | `k_SG` | `parking_alt` (km) | `min_safe_peri` (km) | `v_circ` (m/s) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `earth` | 9.80665 | 6,371.0 | `465.1 cos(lat)` | 288 | 1.225 | 8,400 | 110 | `1.7415e-4` | 220 | 145.0 | 7,772.5 |
| `moon` | 1.625 | 1,737.4 | 4.62 | 210 | 0 | — | 0 | 0 | 100 | 45.0 | 1,634.0 |
| `mars` | 3.721 | 3,389.5 | 241.2 | 215 | 0.020 | 11,100 | 115 | `1.90e-4` | 250 | 150.0 | 3,430.0 |
| `venus` | 8.870 | 6,051.8 | 1.81 | 310 | 1.100 | 14,500 | 180 | `1.90e-4` | 300 | 215.0 | 7,152.0 |
| `mercury` | 3.700 | 2,439.7 | 3.03 | 340 | 0 | — | 0 | 0 | 150 | 67.5 | 2,917.0 |
| `belt_ceres` | 0.284 | 469.7 | 92.6 | 130 | 0 | — | 0 | 0 | 50 | 22.5 | 347.0 |
| `belt_psyche` | 0.124 | 111.0 | 46.2 | 130 | 0 | — | 0 | 0 | 25 | 11.25 | 106.0 |
| `jupiter_io` | 1.796 | 1,821.6 | 75.3 | 110 | 0 | — | 0 | 0 | 100 | 45.0 | 1,761.0 |
| `jupiter_europa` | 1.315 | 1,560.8 | 32.0 | 102 | 0 | — | 0 | 0 | 100 | 45.0 | 1,389.0 |
| `jupiter_ganymede` | 1.428 | 2,634.1 | 26.8 | 110 | 0 | — | 0 | 0 | 120 | 54.0 | 1,895.0 |
| `jupiter_callisto` | 1.235 | 2,410.3 | 10.5 | 108 | 0 | — | 0 | 0 | 120 | 54.0 | 1,684.0 |

*(Phobos `g0 = 0.0057 m/s^2`, Deimos `g0 = 0.0030 m/s^2`, Trojans `0.018..0.024 m/s^2`, and NEAs `0.00005..0.00629 m/s^2` are airless microgravity bodies requiring `anchor_grapple: True` on touchdown.)*

### 4.2 Orbital Mechanics, Astrodynamics Constants & Propellant Stoichiometry

- **Constants:** `sim_hours_per_tick = 8.64 h` (`31,104 s/tick`), `AU_KM = 149,597,870.7`, `LIGHT_SPEED_KMS = 299,792.458`, `G0_MS2 = 9.80665`, `MU_SUN = 1.32712440018e11 km^3/s^2`, `MU_EARTH = 398,600.4418 km^3/s^2`, `MU_MOON = 4,904.8695 km^3/s^2`, `MU_MARS = 42,828.37 km^3/s^2`, `MU_JUPITER = 126,686,534.0 km^3/s^2`.
- **3D J2000 Kepler Propagation:** Mean anomaly `M(t) = M_0 + 2*pi * (t_hours / T_hours)`, Kepler's equation `E - e * sin(E) = M`, perifocal `x_p = a * (cos(E) - e)`, `y_p = a * sqrt(1 - e^2) * sin(E)`, rotated by `(inc_deg, lon_asc_node_deg, arg_periapsis_deg)` across hierarchical `ParentBody` frames (`Sun`, `Earth`, `Moon`, `EarthMoonL1`, `EarthMoonL2`, `EarthMoonL4`, `EarthMoonL5`, `SunEarthL1`, `SunEarthL2`, `Mars`, `Jupiter`).
- **Earth Orbital Shells** (`a` = semi-major axis; altitude = `a - 6,378 km`; launches from an Earth spaceport pay `dv_plane` to reach the shell's inclination):

  | Node | Altitude (km) | `a` (km) | Inclination (deg) | Market hub |
  | :--- | :---: | :---: | :---: | :---: |
  | `leo_equatorial` | 400 | 6,778 | 2.5 | yes |
  | `leo_return` | 400 | 6,778 | 51.64 | yes |
  | `leo_freeflyer` | 560 | 6,938 | 28.5 | no |
  | `sso_polar` | 620 | 6,998 | 97.6 | yes |
  | `meo_ring` | 20,200 | 26,578 | 55.0 | yes |
  | `geo_ring` | 35,786 | 42,164 | 0.2 | yes |

- **Cislunar Nodes:** `lunar_gateway` (`EML-1`), `eml2_halo`, `eml4_shipyard`, `sel1_sentinel`, `llo_depot` (`100 km`). Surface launches from bodies with low parking orbits (`earth_*`, `moon`, `mars`, `venus`) must insert into low parking orbit first (`<= 4` RK4 launches per company per tick).
- **Oberth Patched-Conic Burn, Tsiolkovsky Equation & SEP Jet-Power Cap:**
  - Hyperbolic periapsis burn from circular parking orbit (`r_p`, `v_circ = sqrt(mu / r_p)`, `v_esc = sqrt(2) * v_circ`):
    `dv_oberth = sqrt(v_inf^2 + v_esc^2) - v_circ`
  - Tsiolkovsky propellant consumption:
    `dv = Isp_vac * 9.80665 * ln(m_0 / m_f)` -> `m_prop = m_0 * (1 - exp(-dv / (Isp_vac * 9.80665)))`
  - Solar-electric Hall thruster (`xenon_hall`) continuous power-limited thrust (kN):
    `F_sep_kN = (2.0 * 0.65 * P_avail_kW) / (Isp_s * 9.80665)`

| Propellant | Base Vac Isp (s) | `tank_mass_frac` | `lox_frac` | Fuel Commodity | Stoichiometric Mass Split | Gate |
| :--- | :---: | :---: | :---: | :---: | :--- | :--- |
| `kerolox` | 342.0 | 0.042 | 0.720 | `rp1` | `72.0% lox` + `28.0% rp1` | Atmospheric / Orbital |
| `methalox` | 378.0 | 0.048 | 0.780 | `lch4` | `78.0% lox` + `22.0% lch4` | Atmospheric / Sabatier / Orbital |
| `hydrolox` | 455.0 | 0.075 | 0.857 | `lh2` | `85.7% lox` + `14.3% lh2` | Atmospheric / Electrolysis / Orbital |
| `lh2_ntp` | 880.0 | 0.115 | 0.000 | `lh2` | `100.0% lh2` | `vacuum_only` (Orbital Shipyard + `thorium_isotopes` + `zero_g_semiconductors`) |
| `xenon_hall` | 2,900.0 | 0.110 | 0.000 | `xenon` | `100.0% xenon` | `vacuum_only` (Orbital Shipyard + `refined_rare` + `pgms` + `zero_g_semiconductors`) |

- **Physical Stage Dry-Mass Floor:** `m_dry = max(0.6, m_prop * tank_mass_frac * (0.82 if vacuum_built else 1.0) + m_engines + 0.004 * (eps - 8) + m_reusable + 0.45)`, where `m_engines` is `max(F_total_kN / 1150, 0.08 * N_eng)` for chemical, `3.2 + F_total_kN / 95` for `lh2_ntp`, and `0.8 + 0.45 * F_total_kN` for `xenon_hall`; `m_reusable = min(4.5, 0.6 + 0.012 * m_prop)` when `reusable == true`. `vacuum_only` is auto-enforced if `cargo_capacity_t > 80 t`, `solar_area_m2 > 300 m^2`, `radiator_area_m2 > 220 m^2`, `frame == "frame_shipyard"`, or any stage/module is nuclear/electric.

### 4.3 Thermodynamics, Geometric Eclipses, Cryogenics, Industrial Primitives & Macro Economics

1. **Continuous Orbital Eclipse Duty-Cycle & Stefan-Boltzmann `T^4` Thermal Bus:**
   - Rather than binary whole-tick `0%` blackouts, `ContinuousOrbital` nodes average their sunlit fraction continuously over each `8.64 hr` tick (`~0.66` in LEO, `~0.86` in MEO, `~0.88..0.98` in SSO, `~0.96..0.995` in GEO, `~0.60` in LLO, `~0.66` in LMO, `1.00` at SEL-1/EML-4/Gateway), while lunar and planetary surface nodes preserve real 14-day diurnal lunar nights and `40 K` PSR permanent shadow!
   - Per-assembly heat balance (`8` substeps/tick, zero wireless thermal pooling):
     `Q_rad = P_rad_cap * louver(T_bus) * (T_bus^4 - T_sink^4) / 9.190e9` (proportional to `sigma * eps * A * (T_bus^4 - T_sink^4)`), with thermostatic louver `clamp((T_bus - 268) / 18, 0.045, 1.0)` and MLI conductive leak `Q_mli = (0.011 + 0.00075 * m_proxy) * (T_bus - T_env)`.
   - **Radiative Cold Sinks (`T_sink`):** `40 K` in `PermanentShadow` lunar polar craters (`shackleton_crater`, PSR sites), `95..112 K` Jovian/Trojans, `112..135 K` Main Belt, `165..212 K` MEO/GEO/Halo/SEL-1, and `245..265 K` sunlit LEO (`195 K` in LEO umbra).
   - **Thermal Operating Envelope:** Freeze damage `< 218 K`; cold-electrolyte battery discharge derating `< 238 K` (`1 / (1 + 0.22*d + 0.045*d^2)` where `d = 238 - T_bus`); nominal `238..345 K`; thermal throttle `345..410 K`; thermal runaway damage `> 395 K`.
   - **Spent upper stages remain live assemblies.** After a launch the vehicle stays at its orbital node with residual cryogenic propellant in its tanks and a small radiator (Starter Lifter Mk-I: `heat_reject_kw = 6 + 0.75 * 12 m^2 = 15 kW` against `4 kW` base bus heat). Every `1 kW` of commanded `cryocooler_kw` adds `1.15 kW` of bus heat, so commanding more than roughly `9 kW` of cryocooler on such a stage drives `T_bus > 395 K` -> `-28% health/tick` -> wreck (`health <= 0.05`), and dead hulks raise node debris & collision risk for everyone. Instead vent the residual propellant (`step_site` actuator `"vent": {"lh2": t, "lox": t}` - it drains matching **node inventory** at that node before the assembly's tanks), keep `cryocooler_kw` within radiator margin, or `scrap_assembly` it (not while in transit; wrecks yield only `0.35 * dry_mass` metals).
2. **Second-Law Carnot ZBO Cryogenics (`[LOX 90.2 K, LH2 20.3 K, LCH4 111.6 K]`):**
   - Passive `300 K` radiators cannot reject heat below `T_boil`. Active cryocooler coefficient of performance:
     `COP_i = clamp(0.28 * T_boil_i / max(15.0, T_hot - T_boil_i), 0.005, 1.20)`, `P_zbo_elec_i = Q_leak_i / COP_i`.
   - Unlifted heat self-pressurizes tank ullage (`lox_ullage_kpa`, `lh2_ullage_kpa`, `lch4_ullage_kpa`); once ullage exceeds `285 kPa`, relief valves vent vapor (`H_fg = [59.2, 123.9, 141.7] kWh/t`).
3. **Composable Industrial Primitives:**
   - **`mass_driver` (`fire_mass_driver`):** Electromagnetic linear catapult deployed on airless, low-gravity bodies (`<= 25.0 t` cargo per `mass_driver` module per shot, `0.0 t` chemical propellant). Consumes stored battery + live surplus electrical energy at `62%` linear-induction efficiency:
     `E_J = (0.5 * m_kg * v_launch_ms^2) / 0.62`, `E_kWh = (0.5 * m_tonnes * 1000.0 * v_launch_ms^2) / (3.6e6 * 0.62)`.
   - **`compute_cluster`:** Draws `180 kWe` continuous bus power per module (`4.5 PFLOPs` nominal) coupled to `T^4` radiator rejection (junction factor `1.0` for `218..=335 K`, linear throttle `335..385 K`, `0.0` outside) and active `high_gain_pass` downlink bandwidth (`min(raw_PFLOPs, pass_bandwidth_kbps / 1200.0)`). Settles continuous revenue into `"orbital_compute"`.
   - **`solar_power_transmitter`:** Beams continuous clean baseload power (`MWh/tick`) from Earth orbital shells (`geo_ring` coupling `1.00`, `meo_ring` / `sso_polar` `0.88`, LEO shells `0.62` x live geometric eclipse flux) into `"beamed_energy"`.
   - **Zero-G Orbital Manufacturing:** `zero_g_semiconductors`, `zblan_fiber` (`zblan_optical_fiber`), and `zero_g_biopharma` require undisturbed orbital microgravity (`microgravity_disturbed_tick`) and physical reentry return to Earth for export settlement.
4. **Asymmetric Earth Supply, Bid/Ask Spread, Elastic Civilizational Demand & Uniform Batch Orderbook:**
   - Catalog `spot_prices_earth` / `spot_prices_by_hub` report mid prices (`ref_price * m0`). Earth `spot_trade` buys (`delta_tonnes > 0`) execute at ask (`1 + bid_ask_spread / 2 = 1.07x` over mid for `bid_ask_spread = 0.14`) multiplied by the continuous path-independent exponential AMM price-impact factor (`k = 0.00026` for chemical propellants `lox`/`lh2`/`rp1`/`lch4`, `k = 0.0052` for `xenon`, metals, and parts) and the spaceport's regional multiplier. Non-export terrestrial commodities sold back to Earth incur a `0.50x` scrap haircut (`sell_price < buy_price` across all 50 spaceports — zero NPC round-trip arbitrage).
   - **4 Elastic Civilizational Offtake Curves (`GET /v1/market/macro`):**
     `P(Q_world) = P_base / (1.0 + 0.65 * (Q_world / Q_cap(tick)))`
     - `beamed_energy`: `$480/MWh` base (`Q_cap` `115 -> ~161 MWh/tick` over 10,080 ticks; LEO hubs saturate rapidly while GEO/MEO couple at `0.88..1.00` with high sunlit duty cycle).
     - `orbital_compute`: `$620/PFLOP-tick` base (`Q_cap` `90 -> ~128 PFLOP/tick` over 10,080 ticks; cold-sink PSR/deep-space radiators avoid LEO `T^4` thermal throttling).
     - `zero_g_manufacturing`: `$175,000/t` ZBLAN index base (`zero_g_semiconductors` `$137,700/t`, `zblan_fiber` `$175,000/t`, `zero_g_biopharma` `$241,800/t` Earth export base; `Q_cap` `62 -> ~223 t` over 10,080 ticks).
     - `rare_metals`: `$105,000/t` PGMs index base (`refined_rare` `$58,500/t`, `thorium_isotopes` `$92,000/t`, `pgms` `$105,000/t` Earth export base; `Q_cap` `135 -> ~432 t` over 10,080 ticks).
     Spot export sales (`delta_tonnes < 0` on physically returned provenance-backed `zero_g_semiconductors`, `zblan_fiber`, `zero_g_biopharma` -> `"zero_g_manufacturing"`, and `pgms`, `thorium_isotopes`, `refined_rare` -> `"rare_metals"`) integrate `P(Q)` analytically so proceeds are 100% path-independent.
   - **Per-Tick Uniform-Price Batch P2P Orderbook (`post_market_order`):** Orders rest mid-tick and clear once per tick in Stage 7 at a single volume-maximizing uniform price `P*` per `(node_id, commodity)` with `50 bps` (`0.5%`) clearing fee, physical node custody enforcement, buyer price-improvement refund, and self-trade prevention.
   - **Active-Infrastructure Wealth (`NEV`):** Liquid Cash + Escrowed Cash + Appraised Active Off-Earth Infrastructure (`1.10x` active placement value; `health <= 0.05` wrecks discounted to `0.05x`) + Active Fleets, Recovered Boosters & Secondary Earth Pads + Conservative Hub Stockpiles - Credit Debt.

---

## 5. 3-Tier Ground-Station Pass & Friis Bandwidth Model

Every company begins with one `150 Mbps` ground dish at `home_spaceport.lon_deg`. As Earth rotates `129.6 deg/tick`, each operational dish sweeps a **`+-118 deg`** longitudinal visibility cone (`angular_diff(lon_deg + 129.6 * tick, target_ecliptic_lon_deg) <= 118 deg`). Additional longitudinal dishes (`build_earth_pad` with `with_ground_dish: true`), orbital/halo `comms_relay` assets, or P2P dish/relay peering (`set_peering_policy`) expand high-gain duty cycle up to 100%. Earth surface spaceports always evaluate to `high_gain_pass` (`0` lag).

1. **Tier 1 — `high_gain_pass`:**
   - Target lies inside an owned dish cone, is bridged by an unoccluded owned `comms_relay` (`1.35x` optical boost), or peers through an affordable public rival dish/relay.
   - **Friis `1/r^2` Downlink Bandwidth (`pass_bandwidth_kbps`):**
     `BW_raw = (max(25.0, dish_mbps) * 1000.0) / (max(0.015, r_AU)^2 * 400.0)`
     `pass_bandwidth_kbps = clamp(BW_raw * (1.35 if relay_boosted else 1.0), floor_kbps, cap_kbps)`
     (`floor_kbps = 25,000` for `r_AU <= 0.02`, `80` deep space; `cap_kbps <= 500,000`).
   - Downlinks full assembly hardware registers, node inventories, and Friis-budgeted `GeoScanCell` & RK4 flight traces. Remote uplinks dispatch immediately with round-trip speed-of-light delay `light_lag_ticks = ceil(2 * light_time_s / 31104)`.
2. **Tier 2 — `low_rate_beacon`:**
   - Outside all high-gain cones, not physically occluded (`8.0 kbps` public tracking beacon).
   - Telemetry exposes only a ~128-byte housekeeping beacon (`assembly_id`, `label`, `blueprint_id`, `node_id`, `link_tier: "low_rate_beacon"`, `alive`, `health_bucket`, `power_ok`, `fault_flag`, `next_pass_tick`), redacting detailed `hardware` registers, `inventories` (listed in `redacted_inventory_nodes`), and `geo_scans`.
   - **Store-and-Forward Command Queue:** Remote actions targeting `low_rate_beacon` (or `occluded_blackout`) nodes are never silently dropped — they enqueue into `command_queue` returning `command_id`, `queued_for_pass_tick`, and `execute_tick`, transmit automatically on AOS pass acquisition, and can be cancelled prior to pass uplink via `cancel_queued_command`.
3. **Tier 3 — `occluded_blackout`:**
   - Hard physical occultation: lunar far-side surface (`cos(lat) * cos(lon) < -0.05` or `farside_relay`) without a lunar orbital/L2/L4 relay (`eml2_halo`, `lunar_gateway`, `llo_depot`, `eml4_shipyard`), or `3.5 deg` solar corona conjunction without a non-collinear heliocentric relay bridge.
   - Live telemetry returns `{status: "blackout", link_tier: "occluded_blackout", next_pass_tick}`; uplinks enter `command_queue`; **onboard `step_site(telem, mem)` and `step(telem, mem)` continue executing locally at zero light-time lag**.

---

## 6. Flight & Site Autonomy VM Contract (Pure Interface Specification)

### 6.1 Deterministic Python-Subset VM Limits & Grammar
- **Entry Points:** `def step(telem, mem): -> dict` (`upload_flight_software`) and `def step_site(telem, mem): -> dict` (`upload_site_autonomy`, mandatory on all off-Earth mining, refining, fabrication, shipyard, rover, relay, catapult, power-beaming, and compute assemblies).
- **Budgets:** Source `<= 24,576 bytes`; Flight VM `4,000 ops/step` (`0.5 s` step), `12,000,000 ops/flight`, `65,536 bytes` `mem`; Site VM `2,400 ops/tick`, `16,384 bytes` persistent `mem`; recursion depth `<= 16`, collection length `<= 256`. If `step_site` raises a `VmError` or `sel_latched == True`, previous actuator commands remain latched at full power draw until cleared.
- **Grammar & Builtins:** `import math`, `def`, `if/elif/else`, `while`, `for x in range/list`, arithmetic (`+ - * / // % **`), boolean logic (`and or not`), comparisons, ternary `a if c else b`, dicts (`d[k]`, `d.get(k, default)`), lists, IEEE-754 `f64` floats, ints, bools, strings, `None` (zero I/O, imports, or reflection). Builtins: `abs`, `fabs`, `sqrt`, `sin`, `cos`, `tan`, `asin`, `acos`, `atan`, `atan2`, `hypot`, `exp`, `log`, `log10`, `pow`, `floor`, `ceil`, `round`, `radians`, `degrees`, `clamp(x, lo, hi)`, `min`, `max`, `sum`, `len`, `int`, `float`, `bool`, `isnan`, `isinf`, `range`, `math.pi`, `math.e`, `math.tau`.
- **Not supported (compile error):** `is` / `is not` (use `== None` / `!= None`), `lambda`, `class`, `try`/`except`/`finally`, `with`, `global`/`nonlocal`, `del`, `assert`, `yield`, and augmented operators other than `+=`, `-=`, `*=`, `/=` (no `//=`, `%=`, `**=`). `in` / `not in` membership is supported.

### 6.2 Flight Computer `step(telem, mem)` I/O Contract

- **`telem` Input Keys (`dict`):**
  - *Kinematics & Orbit:* `phase` (`str`), `body_id` (`str`), `t` (`s`), `alt_m`, `r_m`, `body_radius_m`, `downrange_m`, `pad_error_m`, `v_radial_ms`, `v_tangential_ms`, `v_rel_tangential_ms`, `v_surface_ms`, `v_air_ms`, `wind_shear_ms`, `orbital_speed_ms`, `speed_ms`, `apoapsis_m`, `periapsis_m`, `target_alt_m`, `target_orb_vel_ms`, `escape_vel_ms`, `rot_vel_ms`, `body_g_ms2` (`gravity_ms2`), `local_g_ms2`.
  - *Aero, Thermal & Propulsion:* `mach`, `dyn_pressure_pa`, `max_q_limit_pa`, `aoa_deg`, `atm_pressure_pa`, `heat_flux_wm2`, `convective_heat_wm2`, `radiative_heat_wm2`, `ablator_remaining_t`, `g_load`, `mass_t`, `stage_idx`, `stage_fuel_t`, `engine_count`, `single_engine_thrust_kn`, `min_throttle` (`0.32`), `max_thrust_kn`, `isp_eff_s`, `nozzle_eps`, `max_accel_ms2`, `twr_local`, `stopping_dist_m`, `fairing_attached`.
  - *EDL, Surface & CW Docking:* `max_touchdown_speed_ms`, `chutes_deployed`, `chute_max_mass_t`, `mars_retro_required`, `terrain_slope_deg`, `boulder_hazard`, `anchor_required_above_ms`, `anchor_grapple_armed`, `rel_x_m`, `rel_y_m`, `rel_vx_ms`, `rel_vy_ms`, `range_m`, `closing_speed_ms`, `cone_angle_deg`, `mean_motion_rad_s`, `max_rcs_accel_ms2`, `rcs_fuel_t`.
- **Return Command Keys by `FlightPhase` (`dict`):**
  - `ascent`: `{"throttle": 0.0 | 0.32..1.0, "active_engines"?: 1..=N, "pitch_deg": -90.0..90.0, "stage_sep"?: bool, "fairing_jettison"?: bool}`
  - `booster_landing`: `{"throttle": 0.0 | 0.32..1.0, "active_engines"?: 1..=N, "pitch_deg": -180.0..180.0}`
  - `atmospheric_reentry`: `{"aoa_cmd_deg": -30.0..30.0, "bank_deg": -180.0..180.0, "throttle"?: 0.0 | 0.32..1.0, "active_engines"?: 1..=N}`
  - `powered_descent`: `{"throttle": 0.0 | 0.32..1.0, "active_engines"?: 1..=N, "pitch_deg": -180.0..180.0, "divert_cmd_ms"?: 0.0..12.0, "anchor_grapple"?: bool}`
  - `orbital_docking`: `{"thrust_x": -1.0..1.0, "thrust_y": -1.0..1.0}`

### 6.3 Edge Site Autonomy `step_site(telem, mem)` I/O Contract

- **`telem` Input Keys (`dict`):**
  - *Environment & Power:* `tick`, `node_id`, `in_transit`, `solar_flux`, `ticks_to_lighting_change`, `env_temp_k`, `ambient_temp_k`, `bus_temp_k`, `solar_gen_kw`, `nuclear_gen_kw`, `base_draw_kw`, `recipe_energy_mult`, `full_duty_draw_kw`, `heat_gen_kw`, `heat_reject_kw`, `battery_kwh`, `battery_cap_kwh`, `battery_pct`, `last_power_ratio`, `last_thermal_ratio`.
  - *Thermal, Cryo, ISRU & Avionics:* `loop_a_kpa`, `loop_b_kpa`, `coolant_loop_cmd`, `heater_kw_cmd`, `cryocooler_kw_cmd`, `lox_ullage_kpa`, `lh2_ullage_kpa`, `lch4_ullage_kpa`, `fuel_lox_t`, `fuel_lh2_t`, `fuel_lch4_t`, `drill_rpm`, `drill_bit_temp_k`, `auger_glaze_mm`, `auger_motor_amps`, `stack_fouling`, `stack_temp_k`, `cell_voltage_v`, `solar_dust_coat`, `gimbal_az_deg`, `edac_seu_count`, `sel_latched`, `health`, `tps_integrity`, `repair_parts_needed_t`, `flare_active`, `cme_eta_ticks`, `in_conjunction`, `has_active_fault`, `anomaly_code`, `fault_stress`, `recipe_streak`, `orbital_debris_t`, `collision_risk_pct`, `public_beacon`, `storage_used_t`, `storage_cap_t`, `inv_<commodity>` (all 18 commodities), `dep_<commodity>` (`regolith`, `water_ice`, `rare_earths`, `thorium_isotopes`, `pgms`).
- **Return Actuator Keys (`dict`):**
  `{"duty_cycle"?: 0.0..1.5, "enabled"?: bool, "priority"?: 1..5, "recipe"?: str, "extract_target"?: str, "power_beam_target_node"?: str, "auto_repair"?: bool, "repair_kw"?: 0.0.., "heater_kw"?: 0.0..150.0, "cryocooler_kw"?: 0.0..120.0, "coolant_loop"?: 0|1|2|3 | "stowed"|"loop_a"|"loop_b"|"dual", "drill_rpm"?: -120.0..180.0, "bakeout_kw"?: 0.0..50.0, "purge_valve_open"?: bool, "eds_dust_sweep_kw"?: 0.0..25.0, "gimbal_dither"?: bool, "edac_scrub"?: bool, "avionics_power_cycle"?: bool, "evade_conjunction"?: bool, "vent"?: {commodity: tonnes}}`
