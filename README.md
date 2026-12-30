# Galileo Plugins

First-party plugins for [Galileo](https://github.com/gordtulloch/Galileo), the cross-platform astrophotography imaging application. Plugins add domain-specific capabilities without touching the core application — distributed as ZIP packages, installed through **Options > Plugins** inside Galileo.

---

## Plugins in this repository

| Plugin | Description | Version |
|--------|-------------|---------|
| [vstarget](#vstarget) | AAVSO variable-star planning and photometric analysis | 1.0.0 |
| [kasa_switch](#kasa_switch) | Control TP-Link Kasa smart plugs and power strips (e.g. HS300) | 1.0.0 |
| [switchbot_bot](#switchbot_bot) | Press or switch SwitchBot Bot devices over Bluetooth LE (e.g. to power a Seestar) | 1.0.0 |
| [generic_relay](#generic_relay) | Control generic HTTP-toggled Internet relay boards | 1.0.0 |
| [allskycam](#allskycam) | Latest image and animation from an indi-allsky all-sky camera, with an optional dockable pane | 1.0.0 |
| [wandererbox](#wandererbox) | Use the Wanderer Astro WandererBox Pro V3, Plus V3 and Dew Terminator on Galileo's Switches page | 1.0.0 |
| [skyshot_solver](#skyshot_solver) | Add the Skyshot blind plate solver, and download its star index from Options | 0.1.0 |
| [tetra3_solver](#tetra3_solver) | Add ESA's tetra3 offline plate solver, and build its star databases for your optics | 0.1.0 |
| [astrometry_solver](#astrometry_solver) | Add astrometry.net plate solving, both a local solve-field and the nova.astrometry.net web service | 0.1.0 |
| [indi_server](#indi_server) | Install and run a local INDI server on Linux and macOS, and choose its drivers | 0.1.1 |
| [scunet_denoise](#scunet_denoise) | Denoise the Library's thumbnails with the SCUNet network (needs a Galileo newer than 0.9.14alpha) | 0.1.0 |

---

## How distribution works

```
push to main
     │
     ▼
GitHub Actions (build-plugin.yml)
  runs build_plugins.py
     │
     ├─ builds  <plugin>/dist/galileo-plugin-<name>-<version>.zip  (not committed)
     ├─ uploads each ZIP to the GitHub release  <name>-v<version>
     └─ updates plugins.json  ◄── served from raw.githubusercontent.com
                                        │
                                        ▼
                               Galileo's MarketplaceClient
                               (Options > Plugins > Marketplace)
```

Every push to `main` that touches a plugin's source or manifest triggers the CI pipeline, which rebuilds the affected plugin's ZIP and updates the `plugins.json` index at the repo root. Galileo's Plugin Marketplace reads that index directly via `raw.githubusercontent.com` — no separate website, no manual upload.

### Repository layout

```
Galileo-Plugins/
├── build_plugins.py        Generic builder — discovers all plugins, builds ZIPs, updates plugins.json
├── plugins.json            Marketplace index (auto-generated — do not edit by hand)
├── .github/
│   └── workflows/
│       └── build-plugin.yml   CI: rebuild on every push that touches plugin source
└── vstarget/               One directory per plugin
    ├── plugin.toml         Galileo manifest (name, version, API range, entry_point)
    ├── pyproject.toml      Python package metadata and dependencies
    ├── build_zip.py        Convenience shim → delegates to ../build_plugins.py
    ├── dist/               Built ZIPs (git-ignored; built locally or by CI, published as release assets)
    ├── vstarget/           Python package (same name as the plugin)
    └── tests/
```

---

## Installing a plugin

### From the Galileo Plugin Marketplace (recommended)

1. Open Galileo and go to **Options > Plugins > Marketplace**.
2. Find the plugin you want and click **Install**.
3. Restart Galileo. The plugin's panel appears in the sidebar on the next launch.

### From a local ZIP file

1. Download the ZIP from the plugin's [GitHub release](https://github.com/gordtulloch/Galileo-Plugins/releases) (e.g. `vstarget-v1.0.0`) or build it locally (see below).
2. In Galileo go to **Options > Plugins > Installed** and click **Install from file…**
3. Select the ZIP. Restart Galileo.

### From source (development)

```bash
# Clone and install the plugin package in editable mode:
git clone https://github.com/gordtulloch/Galileo-Plugins.git
cd Galileo-Plugins/vstarget
pip install -e ".[test]"
```

Galileo's plugin loader will find the package on `sys.path`. You can also symlink or copy the `vstarget/` source directory into Galileo's plugin data folder (`get_plugins_dir()`) alongside a `plugin.toml`.

---

## Building plugins

### CI (automatic)

The workflow in [`.github/workflows/build-plugin.yml`](.github/workflows/build-plugin.yml) triggers on any push to `main` that changes a `*/plugin.toml` or `*/**/*.py` file. It runs:

```bash
python build_plugins.py
```

then uploads each ZIP to a GitHub release tagged `<name>-v<version>` (replacing the asset if that version already exists) and commits the updated `plugins.json` back to the branch with the message `ci: update plugins.json [skip ci]`. ZIPs are never committed, so local builds can't conflict with CI.

### Locally

```bash
# Build every plugin and update plugins.json:
python build_plugins.py

# Build one plugin by directory name:
python build_plugins.py vstarget

# From inside a plugin directory (convenience shim):
python vstarget/build_zip.py
```

Output ZIPs land in `<plugin>/dist/` (git-ignored — use them for **Install from file…**). `plugins.json` is updated at the repo root; commit it with your source change and push — CI publishes the ZIP as a release asset and the Marketplace picks up the new version.

### How `build_plugins.py` works

1. Scans the repo root for subdirectories containing `plugin.toml`.
2. For each, reads `name` and `version` from the manifest.
3. Finds the Python package directory named after the plugin (convention: `<plugin_dir>/<name>/`).
4. Packs `plugin.toml` at the archive root + all `.py` files and `help/*.md` under the package into `<plugin_dir>/dist/galileo-plugin-<name>-<version>.zip`.
5. Writes or updates the matching entry in `plugins.json` with a `raw.githubusercontent.com` download URL.

---

## VSTarget

**Variable-star target planning and photometric analysis** — a first-party Galileo plugin (requirements `VST-*` and `VST-AN-*` in [`docs/plugins/vstarget/`](https://github.com/gordtulloch/Galileo/tree/main/docs/plugins/vstarget)).

VSTarget registers two independent panels inside Galileo's **Science** section:

| Panel | Nav level | Description |
|-------|-----------|-------------|
| VS Targets | Primary | Download AAVSO targets, build observation plans, create Galileo Sessions |
| VS Analysis | Secondary | Photometry, transformation coefficients, AAVSO report export |

### What it does

#### Planning (`vstarget.planning`)

- **Sync from AAVSO** — downloads the current target list from the AAVSO Target Tool API, with optional section filtering (`VST-010`).
- **Sort and filter** — sort by priority, magnitude range, or type; filter to targets observable tonight from your configured site (`VST-020`, `VST-030`).
- **Import from file** — load targets from a CSV export (`VST-040`).
- **Build observation plans** — per-filter exposure plans (`filter`, `count`, `exposure_s`, `interval_s`, `binning`) for any target (`VST-050`).
- **Create a Session** — turn the plan into a Galileo Session, targets in RA order; this is the main use of the panel (`VST-100`).
- **Persist plans** — save and reload observation plans as JSON (`VST-070`).
- **Simbad fallback** — resolve any target name to coordinates via CDS Simbad (`VST-080`).
- **Submit to scheduler** — push a plan into Galileo's multi-night scheduler as a `SchedulerJob` (`VST-090`).

#### Analysis (`vstarget.analysis`)

- **Plate solve** — solve a FITS frame using Galileo's ASTAP backend (`VST-AN-020`).
- **Frame stacking** — mean-stack frames with `astroalign` registration; falls back to unregistered mean if alignment fails (`VST-AN-030`). CPU-bound work dispatched to Galileo's `ProcessPoolExecutor`.
- **Aperture photometry** — ensemble differential magnitude via `photutils`, comparison stars projected through WCS (`VST-AN-040`).
- **AAVSO report export** — AAVSO WebObs Extended-format CSV (`VST-AN-050`).
- **Transformation coefficients** — least-squares fit of Tbv/Tv colour transform from standard-field observations (`VST-AN-060`).
- **Apply transformations** — correct multi-filter `PhotometryResult` sets; passes lone-filter results through unchanged (`VST-AN-070`).
- **Exposure time calculator** — estimate exposure from target magnitude, filter, SNR, and sky brightness (`VST-AN-080`).
- **Finder chart** — DSS image via `astroquery.skyview`, annotated, returned as PNG bytes (`VST-AN-090`).

### Package layout

```
vstarget/
├── plugin.toml                  Galileo plugin manifest
├── pyproject.toml               Build metadata and dependencies
├── build_zip.py                 Shim → ../build_plugins.py vstarget
├── dist/                        Built ZIPs (git-ignored)
├── vstarget/
│   ├── __init__.py              VSTPlugin + VSTAnalysisPlugin (PluginBase subclasses)
│   ├── ui.py                    Qt panel widgets (build_vst_page, build_vst_analysis_page)
│   ├── planning/
│   │   ├── __init__.py          VariableStarPlanner, AavsoTargetToolClient, SimbadClient
│   │   ├── models.py            AavsoTarget, ObservationPlan, FilterConfig, TransformationCoefficients
│   │   ├── planner.py           VariableStarPlanner (central planning service)
│   │   ├── aavso_client.py      AAVSO Target Tool API client
│   │   ├── simbad_client.py     CDS Simbad resolver
│   │   ├── session_builder.py   Builds a Galileo Session from a plan
│   │   └── database.py          JSON plan persistence
│   └── analysis/
│       ├── __init__.py          VariableStarAnalysis (pipeline coordinator)
│       ├── photometry.py        AperturePhotometryEngine, PhotometryResult
│       ├── exposure.py          ExposureTimeCalculator
│       ├── finder_chart.py      FinderChartRenderer
│       ├── platesolve.py        solve_fits (ASTAP wrapper)
│       ├── stack.py             stack_frames (astroalign + asyncio)
│       ├── report.py            AAVSO WebObs Extended CSV writer
│       ├── transform_generator.py  compute_transformation_coefficients
│       └── transform_apply.py   apply_transformation
└── tests/
    ├── conftest.py              Shared fixtures (sample FITS, repo tree)
    ├── test_vst.py              TC-VST-010 … TC-VST-090
    └── test_vst_an.py           TC-VST-AN-020 … TC-VST-AN-100
```

### Dependencies

| Package | Purpose |
|---------|---------|
| `galileo` | Host app — `PluginBase`, `SchedulerJob`, `PlateSolver`, `run_cpu` |
| `astropy` | FITS I/O, WCS projection, image normalisation |
| `astroquery` | AAVSO Target Tool, CDS Simbad, DSS SkyView |
| `photutils` | Aperture photometry |
| `astroalign` | Frame registration (GIL-bound — dispatched to process pool) |
| `numpy` | Array maths, polynomial fitting |
| `pandas` | CSV import/export |
| `matplotlib` | Chart rendering (finder charts, light curves) |
| `requests` | HTTP (AAVSO API) |

Requires Python ≥ 3.11.

### Development setup

```bash
cd Galileo-Plugins/vstarget
pip install -e ".[test]"
pytest                          # full suite
pytest -k "vst_010"             # single test by name fragment
pytest tests/test_vst.py        # planning tests only
pytest tests/test_vst_an.py     # analysis tests only
```

`asyncio_mode = "auto"` is set in `pyproject.toml` — `async def test_...` functions run without `@pytest.mark.asyncio`.

Every test is tagged with its RTM requirement ID and priority:

```python
@pytest.mark.requirement("TC-VST-040")
@pytest.mark.priority("MVP")
def test_tc_vst_040_import_from_file(): ...
```

---

## skyshot_solver

**Skyshot blind plate solver** — registers a solver backend through `PluginContext.register_solver_backend` (core `PLUG-220`), so [Skyshot](https://github.com/ashtree74/skyshot-solver) appears beside ASTAP and the other solvers under Options > Solve and on the Solve screen. Its **Options > Skyshot** page sets the program path and downloads the star index (SHA-256 verified, resumable, never overwriting an installed index).

Experimental. Skyshot publishes no binaries, so the **Build Skyshot engine** workflow (`.github/workflows/skyshot-engine.yml`, run by hand) builds it unmodified from one pinned upstream commit for Windows x64, Linux x64, Linux ARM64 and macOS Apple silicon, using upstream's own tests and packager, and can publish the archives as a release. The plugin downloads the right one and trusts only the SHA-256 values pinned in `skyshot_solver/skyshot_solver/engine_builds.py`: after publishing, commit the copy of that file attached to the release and release a new plugin version. Published builds: release `skyshot-engine-v0.1.0-76f0181` (upstream commit `76f0181`), pinned from plugin 0.1.1. Other computers (an Intel Mac, say) build Skyshot themselves (`cargo build --release --locked`). The plugin has so far downloaded and run the Windows build only, with Skyshot's synthetic demo. Requirements `SKY-010`…`SKY-070`: `docs/plugins/skyshot_solver/` in the Galileo repository.

**Attribution.** Skyshot Solver is Copyright 2026 Adam Jesionkiewicz, licensed under the Apache License 2.0; this plugin contains none of its code, and the prebuilt programs are unmodified builds that keep Skyshot's `LICENSE`, `NOTICE` and third-party notices. The plugin is not part of Skyshot and not endorsed by its author. Skyshot's star indexes are a separate download with their own terms (described by their author as intended for non-commercial use; derived from the ASTAP D80 catalogue and ESA's Gaia DR3), kept with their licence files and not redistributed here. The plugin's own code is GPL-3.0-or-later. See Galileo's `THIRD_PARTY_NOTICES.md`.

```bash
cd Galileo-Plugins/skyshot_solver
pytest tests
python build_zip.py
```

---

## tetra3_solver

**tetra3 plate solver** — registers a solver backend (core `PLUG-220`) for ESA's [tetra3](https://github.com/esa/tetra3), formerly built into Galileo, so it appears beside ASTAP under Options > Solve and on the Solve screen. Its **Options > Tetra3** page chooses a star-pattern database and builds ones matched to a Pier's (or every Pier's) field of view; a solve uses the built database that suits the frame. The plugin installs tetra3 (a pinned git requirement, Apache-2.0) into its own folder. Requirements `T3S-010`…`T3S-050`: `docs/plugins/tetra3_solver/` in the Galileo repository.

```bash
cd Galileo-Plugins/tetra3_solver
pytest tests
python build_zip.py
```

---

## astrometry_solver

**astrometry.net plate solvers** — registers two solver backends (core `PLUG-220`), formerly built into Galileo: a local `solve-field` and the nova.astrometry.net web service (needs an API key; uploads the frame). Its **Options > Astrometry.net** page sets the `solve-field` path and the API key. Requirements `AST-010`…`AST-030`: `docs/plugins/astrometry_solver/` in the Galileo repository.

```bash
cd Galileo-Plugins/astrometry_solver
pytest tests
python build_zip.py
```

---

## scunet_denoise

**SCUNet thumbnail denoiser** — registers a thumbnail processor (core `PLUG-270`) that cleans the Library's thumbnails in the background with [SCUNet](https://github.com/cszn/SCUNet). Its **Options > SCUNet Denoise** page downloads ONNX Runtime and the model; no pip is involved. Needs a Galileo newer than 0.9.14alpha. The model is a release asset of this repository ([`scunet_denoise-model-1`](https://github.com/gordtulloch/Galileo-Plugins/releases/tag/scunet_denoise-model-1)): the SCUNet authors' weights converted to ONNX. No licence is stated specifically for those weights, and they are not covered by this repository's GPL licence. Requirements `SDN-010`…`SDN-060`: `docs/plugins/scunet_denoise/` in the Galileo repository.

```bash
cd Galileo-Plugins/scunet_denoise
python build_zip.py
```

---

## kasa_switch

**TP-Link Kasa smart plug / power strip control** — registers a Galileo Switch device backend (`EQP-SW-010`) for Kasa devices (single plugs like the HS100/HS103/HS105, and multi-outlet strips like the HS300/KP303/EP40), plus a panel for driving them directly without going through Equipment > Switches.

**Note — Third-Party Compatibility:** newer Kasa firmware ships with local control off, so the device works in the Kasa app but is unreachable from Galileo (scan finds nothing, Add by IP shows *Unreachable*, TCP 9999 refused). In the Kasa app, open the device's settings and turn on **Third-Party Compatibility**.

Named `kasa_switch` rather than `kasa` so the installed package never collides with the unrelated, more commonly pre-installed `python-kasa` PyPI package, which also claims the bare `kasa` module name.

### What it does

- **`kasa_switch.protocol`** — a minimal, dependency-free re-implementation of TP-Link's local-network wire format (length-prefixed, XOR-"encrypted" JSON over TCP 9999), following the protocol documented by [Python-KasaSmartPowerStrip](https://github.com/p-doyle/Python-KasaSmartPowerStrip).
- **`KasaSwitchAdapter`** — one switch per outlet: a single plug reports one switch named after the device; a power strip reports one switch per `children` entry, named after each outlet's own Kasa-app alias.
- **Kasa Switches panel** — one tab per configured device (added via the "+" button in the tab bar's corner), each a table of that device's switches with a click-to-toggle status cell and a 5-second poll. Closing a tab removes that device without affecting the others. The device list persists via `QSettings`.

### Package layout

```
kasa_switch/
├── plugin.toml
├── pyproject.toml
├── build_zip.py
├── dist/
├── kasa_switch/
│   ├── __init__.py       KasaSwitchPlugin (PluginBase)
│   ├── protocol.py       encrypt/decrypt + send_command (TCP 9999)
│   ├── adapter.py        KasaSwitchAdapter, KasaOutlet
│   ├── settings.py       KasaSettings (QSettings-backed device list)
│   └── ui.py             build_kasa_page, AddKasaDeviceDialog
└── tests/
    ├── conftest.py
    └── test_kasa.py      TC-KASA-010 … TC-KASA-040
```

### Development setup

```bash
cd Galileo-Plugins/kasa_switch
pip install -e ".[test]"
pytest
```

---

## wandererbox

**Wanderer Astro power boxes on Galileo's Switches page** — supplies *switch profiles* for the WandererBox Pro V3, the WandererBox Plus V3 and the Wanderer Dew Terminator, whose INDI drivers use vendor-specific properties instead of INDI's standard power interface. Installed, each appears on **Equipment > Switches** like any other power box: grouped ports with the vendor's names, dew heaters as 0–100 %, the regulated output's voltage, and readings for voltage, current, temperatures, humidity and dew point.

**A data-only plugin.** It has no panel, settings or connection of its own — Galileo core does all the presenting and talking to the device — so it needs a Galileo with switch-profile support (`PLUG-210`) and logs a warning on an older one. Pegasus, Terrans and any other INDI power box that follows INDI's standard power interface need no plugin at all.

**Not covered:** the WandererBox Lite V3 (the vendor states it has no control functions), and a Pro V3 and a Plus V3 on the same INDI server (the Plus V3 driver reports the same default device name as the Pro V3, so a device is identified by the properties it offers, not its name). The drivers were read from source and the profiles tested against recorded property sets; they have not yet been tried on a real box.

### Package layout

```
wandererbox/
├── plugin.toml
├── pyproject.toml
├── build_zip.py
├── dist/
├── wandererbox/
│   ├── __init__.py       WandererBoxPlugin (PluginBase) — registers the three profiles
│   └── profiles.py       PRO_V3, PLUS_V3, DEW_TERMINATOR (pure data)
└── tests/
    ├── conftest.py
    ├── recorded.py       the three drivers' property sets, from their sources
    └── test_wbox.py      TC-WBOX-010 … TC-WBOX-100
```

### Development setup

```bash
cd Galileo-Plugins/wandererbox
pip install -e ".[test]"
pytest
```

---

## switchbot_bot

**SwitchBot Bot control over Bluetooth LE** — registers a Galileo Switch device backend (`EQP-SW-010`) for SwitchBot Bot buttons, chiefly a Bot fixed over a ZWO Seestar's power button so Galileo can power the telescope on and off. Shown on Equipment > Switches.

Needs the `bleak` package (`pip install bleak`) and a Bluetooth adapter in range of the Bot. It uses `bleak` with its own small protocol layer rather than [switchbotpy](https://github.com/RoButton/switchbotpy) (whose `gatttool` backend is Linux-only), following switchbotpy's command set.

### What it does

- **`switchbot_bot.protocol`** — press / on / off commands (plus the password form), status decoding, scan and per-command connect over `bleak`.
- **`SwitchBotAdapter`** — one switch per Bot; dual-state Bots extend/retract, press-mode Bots press for both. State shown is the last command sent.
- **SwitchBot panel** — **Scan for SwitchBots**, **Add by address…**, and per-Bot **On / Off / Press / Check** with battery and mode. Bots are not polled, to save their batteries.

### Package layout

```
switchbot_bot/
├── plugin.toml
├── switchbot_bot/
│   ├── __init__.py       SwitchBotPlugin (PluginBase)
│   ├── protocol.py       commands, status decoding, scan/send (bleak)
│   ├── adapter.py        SwitchBotAdapter, BotSwitch
│   ├── settings.py       SwitchBotSettings (QSettings-backed Bot list)
│   ├── ui.py             build_switchbot_page, AddBotDialog
│   └── help/plugin.SwitchBotPlugin.md
└── tests/test_switchbot.py   TC-SBOT-010 … TC-SBOT-040
```

---

## generic_relay

**Generic HTTP Internet relay board control** — registers a Galileo Switch device backend (`EQP-SW-010`) for relay boards that toggle each relay via a plain HTTP GET rather than any structured API — the common pattern on cheap ESP8266/Arduino-based Ethernet relay boards.

### What it does

- **`GenericRelayAdapter`** — each relay's on/off URL is built from a user-supplied `str.format()` template with `{ip}` / `{port}` (zero-based relay index) / `{state}` (0/1) placeholders, defaulting to `http://{ip}/30000/{port}{state}`. That default reproduces the reference example exactly: relay 1 on → `http://10.0.0.101/30000/01`, relay 1 off → `http://10.0.0.101/30000/00`. A board with a different scheme is supported by editing the template, not the code.
- **No readback assumed** — most boards in this class have no endpoint to ask "is relay 3 on?", so a switch's displayed state is the last state this adapter commanded, not a polled hardware readout.
- **Internet Relay panel** (on Equipment > Switches) — one tab per configured board (added via the "+" button, which prompts for host/IP, relay count, and the toggle URL template), each a table of that board's relays with a click-to-toggle status cell. No poll timer, since there is nothing to poll. The device list persists via `QSettings`.

### Package layout

```
generic_relay/
├── plugin.toml
├── pyproject.toml
├── build_zip.py
├── dist/
├── generic_relay/
│   ├── __init__.py       GenericRelayPlugin (PluginBase)
│   ├── adapter.py        GenericRelayAdapter, RelayOutlet, DEFAULT_URL_TEMPLATE
│   ├── settings.py       GenericRelaySettings (QSettings-backed device list)
│   └── ui.py             build_generic_relay_page, AddRelayDeviceDialog
└── tests/
    ├── conftest.py
    └── test_generic_relay.py   TC-RELAY-010 … TC-RELAY-040
```

### Development setup

```bash
cd Galileo-Plugins/generic_relay
pip install -e ".[test]"
pytest
```

---

## allskycam

**indi-allsky all-sky camera viewer** — shows the newest image from an [indi-allsky](https://github.com/aaronwmorris/indi-allsky) all-sky camera on your network, as a still and as an animation of the last few images. indi-allsky needs no changes: the plugin follows its existing `/latestimage` redirect to the newest processed JPEG/PNG.

### What it does

- **Its own sidebar section** (`panel_level = "top"`) with a lens-and-horizon icon, holding three tabs: **Latest** (the image as downloaded), **Animation** (the last *n* images, looping) and **Settings**.
- **Settings** — indi-allsky address, optional camera number, how often to check (10 s – 1 h), how many images the animation keeps, animation speed, **Pause during daytime** with a Sun-altitude limit, and **Show animation pane**. **Test connection** tries the form's values without saving. Stored in Galileo's database (`ctx.settings()`), not in a file.
- **Daytime pause** — optional. Computed locally from the selected Observatory's latitude/longitude with Galileo's own solar position (`galileo.planning.visibility.sun_altitude_deg`), not from indi-allsky's idea of day. With no Observatory location it does not pause, and says so.
- **Dockable animation pane** — a pane docked to the Galileo window (movable, floatable) that plays the animation on any screen. Its close button turns the option off; the choice is remembered.
- **Polite to the server** — the redirect is followed by hand, so an image that has not changed since the last check is recognised from the `Location` header and never downloaded again. Downloads run on a worker thread; images are held as compressed bytes and capped at 256 MB in total.
- **Limitations** — unauthenticated access only (an indi-allsky install with *Require login for all views* returns its login page, which the plugin reports); images are kept in memory only, so the animation refills after a restart.

### Package layout

```
allskycam/
├── plugin.toml
├── pyproject.toml
├── build_zip.py
├── dist/
├── allskycam/
│   ├── __init__.py       AllSkyCamPlugin (PluginBase): top-level panel, dock pane, icon, enable/disable
│   ├── config.py         AllSkyConfig: options, ranges, clamping
│   ├── client.py         AllSkyClient: /latestimage, redirect handling, unchanged detection, error mapping
│   ├── daytime.py        check_pause: local Sun-altitude test
│   ├── buffer.py         FrameBuffer: rolling, memory-capped set of recent images
│   ├── cycle.py          run_cycle: one pause-check + fetch, never raises (worker-thread safe)
│   ├── service.py        AllSkyService: timer, worker thread, shared state for every view
│   ├── ui.py             AllSkyCamPage, LatestView, AnimationView, SettingsForm, DockPane
│   └── help/
│       └── plugin.AllSkyCamPlugin.md   in-app help, one section per control
└── tests/
    ├── conftest.py
    └── test_asc.py       TC-ASC-010 … TC-ASC-090 (incl. end-to-end against a local fake indi-allsky)
```

Requirements and design: [`docs/plugins/allskycam/`](https://github.com/gordtulloch/Galileo/tree/main/docs/plugins/allskycam) in the Galileo repository.

### Development setup

```bash
cd Galileo-Plugins/allskycam
pip install -e ".[test]"
python -m pytest
```

---

### indi_server

Runs `indiserver` on the computer Galileo is on (Linux and macOS; it does nothing on Windows). It downloads the Galileo INDI package, verifies it against a signed index and installs it in `~/.indiserver` and shows the one command that needs administrator rights (USB rules, firmware, libraries). It runs only that package, not any other INDI. The panel is a tab on **Equipment > Control Panel**. The zip must be built with the signing public key at `indi_server/indi_server/allowed_signers`. Design: `docs/plugins/indi_server/` in the Galileo repository.

---

## Writing a new plugin

### 1. Create the directory structure

Add a new top-level directory following this layout (the Python package directory **must** have the same name as the `name` field in `plugin.toml`):

```
myplugin/
├── plugin.toml
├── pyproject.toml
└── myplugin/
    └── __init__.py
```

### 2. Write `plugin.toml`

```toml
name        = "myplugin"
version     = "1.0.0"
api_min     = "1"
api_max     = "1"
author      = "Your Name"
description = "What it does in one sentence."
tier        = "third_party"
nav_level   = "secondary"    # "primary" | "secondary"
entry_point = "myplugin"     # top-level importable package name
```

All fields except `nav_level` and `entry_point` are required. `api_min`/`api_max` must bracket Galileo's current plugin API version (currently `"1"`).

### 3. Subclass `PluginBase`

```python
from galileo.plugins import PluginBase, PluginContext

class MyPlugin(PluginBase):
    name = "MyPlugin"
    version = "1.0.0"
    api_version = "1"
    panel_level = "secondary"   # matches nav_level in plugin.toml
    panel_label = "My Plugin"   # nav button label

    def activate(self, ctx: PluginContext) -> None:
        # Optional: register a device backend or session block type.
        # ctx.register_device_backend(category, MyAdapterClass)
        # ctx.register_instruction_type(MyInstructionClass)
        pass

    def deactivate(self) -> None:
        pass

    def build_page(self):
        """Return a QWidget for this panel, or None for a generic placeholder."""
        from PySide6.QtWidgets import QLabel
        return QLabel(f"{self.panel_label}")
```

`activate` and `deactivate` are abstract — both must be implemented. `build_page` defaults to `None` (shows a placeholder).

### 4. `PluginContext` API

| Method | Purpose |
|--------|---------|
| `ctx.register_device_backend(category, cls)` | Add a new device adapter for a `DeviceCategory` (`PLUG-010`, `ARCH-070`) |
| `ctx.register_instruction_type(cls)` | Register a new session block type (`PLUG-020`) — any class with an async `execute(context)` |
| `ctx.get_service(name)` | Retrieve a named core service granted to this plugin at load time |

### 5. Where your panel appears

`panel_level` is the plugin's own declaration of its menu location:

| `panel_level` | Where it appears |
|---------------|-----------------|
| `"science"` | An item in the Science section's menu (`"primary"` and `"secondary"` are older spellings of the same place and still work; `"primary"` also replaces a same-labelled stub) |
| `"equipment:<category>"` | A panel on one Equipment device page, e.g. `"equipment:switch"` for Equipment > Switches |
| `"top"` | Its own top-level icon in the left sidebar. Override `panel_icon_painter()` to return a `draw(painter, rect)` callable for a custom icon; otherwise the generic plugin icon is used |

Further optional hooks on `PluginBase`:

| Hook | Purpose |
|------|---------|
| `dock_label` + `build_dock_widget()` | A pane the user can dock to (or float from) the Galileo window. `dock_initially_visible()` says whether it starts open; `on_dock_visibility_changed(visible)` tells you when the user opens or closes it |
| `on_enabled_changed(enabled)` | Called when the user enables or disables the plugin in Options > Plugins -- stop and restart any background work here, since a disabled plugin must be inert |

`PluginContext` adds `ctx.settings()` (your options, stored in Galileo's database under `plugin.<name>` -- do not use `QSettings` or config files), `ctx.site_location()` (the selected Observatory's `ObservingLocation`, or `None`) and `ctx.set_dock_visible(bool)`.

**In-app help:** put Markdown in a `help/` folder inside your package and name each file for your screen id (`science.<name>.md`, `plugin.<name>.md` for a top-level panel). `build_plugins.py` ships `help/*.md` in the ZIP.

### 6. CI and distribution

Push your new `myplugin/` directory to `main`. The CI pipeline detects the new `plugin.toml`, builds `myplugin/dist/galileo-plugin-myplugin-1.0.0.zip`, publishes it as the `myplugin-v1.0.0` release asset, adds an entry to `plugins.json`, and commits that back. The plugin then appears in Galileo's Marketplace for all users.

To build locally before pushing:

```bash
python build_plugins.py myplugin
```

To bump a version: update `version` in `plugin.toml`, commit, push. CI handles the rest.

---

## `plugins.json` format

The index is a JSON array. Each entry:

```json
{
  "name": "vstarget",
  "description": "AAVSO variable-star target planning and photometric analysis (VST + VST-AN)",
  "version": "1.0.0",
  "tier": "first_party",
  "author": "Gord Tulloch",
  "download_url": "https://github.com/gordtulloch/Galileo-Plugins/releases/download/vstarget-v1.0.0/galileo-plugin-vstarget-1.0.0.zip"
}
```

`build_plugins.py` regenerates this file automatically. Do not edit it by hand.

---

## Plugin manifest reference

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `name` | string | yes | Unique plugin identifier (lowercase, no spaces) |
| `version` | string | yes | Semantic version string (`"1.0.0"`) |
| `api_min` | string | yes | Minimum Galileo plugin API version |
| `api_max` | string | yes | Maximum Galileo plugin API version |
| `author` | string | yes | Author name |
| `description` | string | yes | One-line description shown in the Marketplace |
| `tier` | string | yes | `"first_party"` or `"third_party"` |
| `nav_level` | string | no | `"primary"` or `"secondary"` (informational; the plugin class's `panel_level` decides placement) |
| `entry_point` | string | no | Importable package name; defaults to `galileo.plugins.<name>` |

---

## Licence

All plugins in this repository are released under the [GNU General Public License v3.0 or later](https://www.gnu.org/licenses/gpl-3.0.html), matching Galileo's own licence.
