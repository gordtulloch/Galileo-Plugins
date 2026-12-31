# Changelog — vstarget Galileo plugin

All notable changes to this plugin are documented here ([Keep a Changelog](https://keepachangelog.com/en/1.1.0/) format).

## [Unreleased]

### Fixed

- **Star positions are found when SIMBAD's main server is down.** When the variable star index does not give a position, the SIMBAD lookup used by Analyze and Live Photometry now falls back to SIMBAD's Harvard mirror. It no longer asks for a magnitude, which nothing used, and uses the mirror's per-object page, as the mirror's query service is usually too busy.

## [1.1.1] - 2026-12-28

### Fixed

- **Works with Galileo's renamed hidden-frame column.** Without this version, listing and deleting a session's frames fails on a Galileo that calls them hidden rather than soft-deleted. Frames deleted here are recorded as hidden by you.
- **Analysis failed for a star whose position could not be looked up.** SIMBAD's server was not answering and the measurement went ahead at RA 0, Dec 0. Positions now come from the variable star index first (VizieR, with its Harvard mirror), then SIMBAD, and a star with no position is not measured.
- **A failed analysis says why**, for each session, on screen and in the log (target not in the image, no comparison stars, no plate solution, and so on).
- Comparison star charts are asked for at `apps.aavso.org`, without two redirects.

### Changed

- **Detailed logging** of solving, stacking, analysis (positions, each comparison star, the result), downloads, reports and live readings.

### Added

- **All VSTarget settings are on the plugin's page under Options > Plugins** (`VST-130`): AAVSO API key and observer code, plate solver, VSX limit, observing limits, and capture defaults. The **Settings…** button on VS Targets is gone. The **working directory** setting has been removed, with its folder name in the VS Targets status bar: images come from the Library.
- **Target Tool API Key** has its own field on the AAVSO settings tab, and target downloads use it: the Target Tool does not accept the general AAVSO key. Until it is filled in, the key already saved is still tried.
- **The Photometry button estimates the target's magnitude** and writes it under its name; other variables are only named. Needs a Galileo that hands over the frame.
- **Star Atlas catalogs** (`VST-120`): **AAVSO targets**, the Target Tool list for your observing sections, and **VSX variables**, every variable star brighter than a magnitude set on the plugin's Options page (8 by default). A rejected AAVSO API key is reported as that. Needs a Galileo with plugin catalogs (later than 0.9.13alpha).
- **The background picture shows through VSTarget's screens** (VS Targets, VS Analysis, Transforms and the Options page), as through Galileo's own; several parts had stayed solid. No other change, so no documentation beyond this entry.
- **Live Photometry pane** (`VST-AN-130`–`150`): the magnitude of a variable star in each frame as it is taken, a light curve and CSV export. Opened from **Live Photometry** on VS Analysis. Needs a Galileo that announces every frame (later than 0.9.13alpha), the plugin reinstalled from its zip and Galileo restarted.
- **Labels for the Imaging screen's Photometry button** (`VST-AN-160`): the variable stars (AAVSO VSX, or VizieR's copy of it when AAVSO's server does not answer) and comparison stars (AAVSO VSP) in the frame. Long Gaia names are cut to their last four digits.

### Fixed

- **Photometry, live and on VS Analysis:** sky brightness is taken as the median around the star, so a neighbouring star no longer skews it; the uncertainty now includes the noise on the target, not only the comparison stars' scatter; and a result with fewer than two comparison stars is no longer given. Magnitudes and uncertainties can differ from those of the previous version.

### Changed

- **Stack uses Galileo's processing service** (Siril when Galileo is using it, else Galileo's own functions). Frames that cannot be aligned are left out and reported instead of being averaged in unaligned, colour frames give their green plane, and exposures and sky levels are matched. Needs a Galileo with the processing service (later than 0.9.13alpha), the plugin reinstalled from its zip (1.1.0) and Galileo restarted.

### Removed

- **ACP observing-script export (`VST-060`).** The planning panel creates a Galileo Session (`VST-100`), which is its main use; `export_acp_script` and `script_exporter.py`, which no screen used, are gone. Nothing on screen changes.

### Added

- **Choose the plate solver.** The gear (⚙) on the VSTarget tile under Options > Plugins selects ASTAP or any installed solver plugin for VS Analysis. tetra3, Skyshot and astrometry.net also need their plugins reinstalled from the new zips. Needs the plugin reinstalled and Galileo restarted.

### Changed

- **VS Analysis shows which sessions are done.** A **Processed** light turns yellow once a session is analyzed, or green if it was transformed; **Show Processed?** hides or lists those, and a box heading the first column ticks every listed session. The Gain column is gone. Needs the plugin reinstalled and Galileo restarted.
- **Plate Solve works on one image per session:** the stack when there are several frames (made automatically if needed), otherwise the only frame. Analyze and Calibrate Exposure measure that same image, so Analyze now gives one magnitude per session, timed at the mean of the stacked frames. Needs the plugin reinstalled and Galileo restarted.
- **New Science > Transforms screen: the Transformation Coefficient Generator.** Choose a standard field and a library session of it for each filter, calculate, reject outlier stars on the graph, and save for the selected Pier. **Transform** on VS Analysis now appears only when the Pier has saved transforms, uses them without asking, and calculates the way the standalone VSTarget did. The table and graph each say what they are for, and the graph is see-through like the table. Needs the plugin reinstalled from its zip and Galileo restarted.
- **The telescope and location now come from the Pier and Observatory selected in Galileo.** VSTarget's own telescope presets, latitude and longitude are gone; minimum altitude and Sun altitude stay, under Settings > Limits. **Suggest Exposures** looks for a calibration filed under the Pier's optical tube name. Needs a Galileo with `PluginContext.current_pier()`, the plugin reinstalled from its zip and Galileo restarted.
- **VS Targets opens with its Sections panel collapsed,** giving the target list more room. Click **Sections** to show it; the ticks apply either way. Needs the plugin reinstalled from its zip and Galileo restarted.
- **VS Analysis now looks and works like VSTarget's image display, one row per session.** Columns: Object, WCS and Stacked (green or red lights), Type, Filter, Frames, Exp (s), Binning, UT, Telescope, Instrument, Calibrated, CCD Temp (whole degrees), Gain. Tick sessions (Select All, Clear) and use Stack, Delete, Header, Plate Solve, Analyze, Transform or Calibrate Exposure on the whole session. "Run Photometry" is now **Analyze**. Stacking turns the light green without a window listing files. Double-click a green Stacked light to open the stack. Delete hides frames in the library and leaves the files on disk. Needs the plugin reinstalled from its zip and Galileo restarted.

### Fixed

- **No more "Internal C++ object (TaskThread) already deleted" error when quitting Galileo.** VS Analysis (and Transforms) no longer touch a background thread that Qt has already destroyed with its screen. Needs the plugin reinstalled from its zip and Galileo restarted.
- **Analyze now produces real magnitudes.** The screen never downloaded AAVSO comparison stars, so every frame came out as 99. It now fetches them for each session (looking the star up in Simbad if it is not in your plan), and reports frames it cannot measure, including unsolved ones, instead of listing 99.

### Added

- **A session made by Create Session is a VariableStar session,** and its stars are added to the variable-star targets, so their images appear in VS Analysis once captured, with no need to mark them in the Library. Needs a Galileo with session types.

### Fixed

- **Create Session no longer fails** with "'builtin_function_or_method' object has no attribute 'visible_sessions'". The session now appears on Planning > Sessions already saved, and a second one the same day is numbered "(2)".

### Changed

- **The Download button is now "Submit Query" and is a small button on the "Observable only" row,** under the Sections panel whose ticks it queries.
- **Dither is no longer offered;** sessions made by Create Session have no Dither blocks, including from plans saved with it ticked. Needs the plugin reinstalled from its zip and Galileo restarted.
- **Plate solve, Autofocus and Guiding are now tick-box columns in Observation Targets, set per target.** The collapsible "Session Options" section is gone; New Target Defaults, Preview Session and Create Session are always shown. Clicking a block column's heading sets it for every target and for those added later. A saved plan takes your previous choices.
- **The session and results lists in VS Analysis are transparent too.**
- **Both target tables are transparent,** so the background picture shows through, and the editable cells are white text on that background on the dark theme instead of pale text on a near-white tint.
- **The "Variable Stars" menu item is now "VS Targets", listed above "VS Analysis"** in the Science menu, so planning comes before analysis. The order needs a Galileo that lists a plugin's panels in the order the plugin declares them; the new name needs the plugin reinstalled from its zip and Galileo restarted.

### Added

- **Inline help for both screens.** Variable Stars and VS Analysis now ship `help/science.VSTPlugin.md` and `help/science.VSTAnalysisPlugin.md`, so the **?** button and the per-control tooltips work and Galileo's help audit no longer lists their 40 controls as undocumented. The two target-order arrow buttons carry an explicit help key (their ▲/▼ text has none). Needs the plugin reinstalled from its zip and Galileo restarted.

### Fixed

- **No more `ImportError: sys.meta_path is None` traceback when Galileo exits.** `PlanStore.close()` did an `import contextlib` which fails when called from `__del__` during interpreter shutdown; it now closes the connection with a plain try/except and no import. No visible behaviour change otherwise (no help/wiki impact).

## [1.0.1]

### Changed

- **Variable Star Planning panel layout realigned with the standalone VSTarget planner.** The Variable List and Observation Targets halves now split roughly evenly (the plan side was squeezed to ~40%); the bottom status strip is frameless like the original status bar; and **Session Options** is collapsed by default (tick its title to expand) so the plan table fills the right panel instead of sharing it with the options. No controls were added or removed, so the inline help is unchanged.
- **Distribution ZIP is now a GitHub release asset, not a committed file.** The built ZIP (`vstarget/dist/`) is git-ignored; CI uploads it to the `vstarget-v<version>` release and `plugins.json`'s `download_url` points there. Committed ZIPs conflicted on every merge between a local build and CI's rebuild. No plugin code changed; install from the Marketplace or a downloaded release ZIP as before.
- **Both panels now declare `panel_level = "science"`** (was `"primary"` / `"secondary"`) so the plugin states where it lives -- the Science section -- rather than relying on those older spellings, which Galileo still accepts. Behaviour is unchanged; "Variable Stars" and "VS Analysis" stay in the Science menu.

### Removed

- **SFTP image retrieval (`VST-AN-010`) removed.** `vstarget.analysis.SftpImageRetriever` was only a re-export of Galileo's own Library SFTP adapter (`galileo.library.adapters`), which is core's to own — the plugin never had an SFTP implementation, and its analysis panel takes images from the Galileo library (`VST-AN-100`) rather than fetching them itself. The re-export module, its `paramiko` dependency and its mock-only test are gone.

### Added

- **Photometry runs off the UI thread (core `NFR-PERF-020`), with progress and a Stop button.** A run used to happen in the Run Photometry slot itself, one `asyncio.run()` per frame, which froze the whole window for as long as the measuring took — minutes for a few nights of frames, with no indication it was working. `vstarget/analysis/runner.py` splits the run: `build_jobs()` resolves the selected sessions into self-contained jobs (frames, target with coordinates, filter band) and stays on the UI thread where the library and plan-store connections live, while `run_jobs()` measures with no database or Qt involvement. `PhotometryThread` wraps it in a `QThread` with one event loop for the whole batch, built lazily like the planning panel's `FetchTargetsThread` so the module imports without Qt. The panel reports "Measuring frame N of M" as it goes, disables the controls that would change the run under it, and Stop ends the run after the current frame while keeping the measurements already made. A run still going when the panel closes or the app quits is cancelled and waited for, rather than leaving a `QThread` to be destroyed mid-flight.

- **The "Aperture radius (px)" field is now actually used.** It was read from the panel and then dropped on the floor: `VariableStarAnalysis` always built `AperturePhotometryEngine()` with its 8 px default, so changing the field changed nothing. `VariableStarAnalysis` now takes `aperture_radius` (and optional annulus radii) and the panel passes the field through, rejecting a non-positive or unreadable value before any frames are read. An unspecified sky annulus scales with the aperture at the same 1.5x/2.5x proportion the engine's defaults use, because a fixed 12-20 px annulus sits *inside* an aperture the user widens past 12 px — the star would have been measured as its own background.

- **`TC-VST-AN-040`/`TC-VST-AN-100` tests added** for the aperture wiring (default, scaled annulus, explicit annulus override, and the radius reaching the engine through `run_jobs`) and for the runner (`build_jobs` resolving sessions to frames with per-session target/filter, the single-selection name override, the catalogued-filter fallback, sessions whose frames have left the disk, and `run_jobs` progress reporting plus cancellation keeping partial results).

- **The analysis panel's Input Images section is now library-based, not folder-based (`VST-AN-100`).** It used to ask for a directory of FITS files, which meant knowing where the library had filed the frames and then measuring whatever happened to be in that folder. It now lists the image library's own sessions for every target designated a variable star — the `VariableStars` row written by Library > Images > right-click > *Add Variable Star* — grouped by target, each session showing its date, filter, frame count, telescope and exposure, with multi-select (selecting a target takes all of its sessions). The list re-reads the library whenever the panel is shown, and a Refresh button covers a target designated while it is already open. Target star and Filter band fill themselves in from a single-session selection; a wider selection reports each session under its own catalogued target and filter, so one run can cover several nights or several stars. The target's RA/Dec now comes from the saved observation plan when the star is in one, so the photometry aperture lands on the star instead of the centre of the frame. Where no target has been designated yet, the panel says so and names the context-menu action to use.

- **`vstarget/analysis/library_sessions.py` added** — the read side of that: `variable_star_targets()`, `list_variable_star_sessions()`, `session_frames()` and `session_target_coordinates()`, over core `galileo.library`'s own models rather than a database of its own. A session's calibrated frames are preferred where it has them (photometry on uncalibrated frames carries the bias/dark/flat signature into the magnitudes), falling back to its raw lights where it was never calibrated; soft-deleted frames and rows whose file has since left the disk are skipped; a session with no light frames never appears, since there would be nothing to measure. Object names are matched case- and whitespace-insensitively against the designated name and reported under the designated spelling, so a FITS `OBJECT` of `r leo` doesn't split `R Leo` into a second group. The module holds no Qt, so it is testable against a migrated database alone.

- **`TC-VST-AN-100` tests added** covering the listing (only designated targets, newest session first, empty sessions dropped, case-insensitive narrowing), frame selection (calibrated preferred, raw fallback, missing files and soft-deleted rows skipped) and the empty-library case, against a migrated throwaway library database.

- **`AavsoVspClient` added (`VST-EXT-010`), closing a real gap rather than a stale test.** `TC-VST-EXT-010` had been failing because the AAVSO VSP half of this plugin's external AAVSO interface was never ported: no VSP client existed anywhere, and `VariableStarAnalysis._comparison_stars` was an empty list nothing ever populated, so ensemble differential photometry (`VST-AN-040`) had no comparison stars to work against. `vstarget/planning/vsp_client.py` now fetches a target's comparison-star sequence from the VSP chart API, retrying a stalled request with increasing waits (the API stalls under load) and degrading to an empty chart on failure rather than taking down an analysis run. Stars are returned in the shape `run_photometry` already consumes — `ra`/`dec` converted from VSP's sexagesimal strings to decimal degrees, one `mag_<band>` key per requested filter — with stars lacking a magnitude in the requested band, or carrying unparseable coordinates, dropped. `VariableStarAnalysis.load_comparison_stars()` wires it in. The chart ID travels with the stars since an AAVSO report must cite it, though the report writer still emits a literal `na` in that position.

- **`TC-VST-EXT-010` extended beyond its `hasattr` checks.** The original assertions are kept, and two behavioural tests added: one parses a VSP chart fixture and asserts the dropped-star rules, the per-band ensemble split, and the sexagesimal-to-degrees conversion (cross-checked against `astropy.SkyCoord`); the other asserts a failed lookup yields an empty chart instead of raising.

- **Variable Star Planning panel restored to the standalone VSTarget layout.** `build_vst_page()` previously returned a simplified placeholder (a section text box, a 5-column target table and a 3-field plan form) that bore no resemblance to the application this plugin was ported from. It now returns the real planner: a horizontal split with the AAVSO Variable List on the left — Settings/Download buttons, the nine section checkboxes with Select All/None, the Observable-only / Priority-only / Hide-solar-conj. filters, free-text search, the 10-column sortable target table with priority stars, solar-conjunction greying, rich tooltips and an AAVSO VSX / WebObs / campaign-notice context menu, and Add All Visible / Add Selected — and the Observation Targets plan on the right, with move up/down, Remove, Clear All, the 8-column table whose Filter/Count/Interval/Binning cells edit in place, the running target-and-total-exposure summary, New Target Defaults with Apply to All and Suggest Exposures from Calibration, and a status strip carrying the telescope name, plan-database indicator and working directory. No menu bar is reproduced — Galileo owns the application chrome, and the analysis entries the old File/Analysis/SeeStar menus carried belong to the VS Analysis panel.

- **The plan now creates a Galileo session instead of an iTelescope script (`VST-100`).** Where the standalone app ended at an ACP `.txt` file, the panel's Preview Session / Create Session buttons build one session on Planning > Sessions containing every plan target in RA order: a Target block and one Image block per configured filter (count × interval, binning), with optional Plate solve, Autofocus, Dither and Guiding blocks replacing the old `#defocus`/`#vphot`/`#platesolve`/`#filteroffsets` script directives, which had no meaning in a session. It attaches through the host's own `SessionsPageWidget.create_session_for_target` entry point so the new session inherits the active Pier and that Pier's scheduler, and falls back to writing a `.gses` file when no host window is present. `VST-060`'s ACP exporter is untouched and still serves script-consuming remote-telescope networks.

- **`vstarget/planning/page.py`, `table_models.py` and `session_builder.py` added.** The panel widget, its three Qt item models (`VariableListModel`, `VariableFilterProxy`, `TargetsModel`), and the plan-to-session block builder with its plan validator. Mirrors the standalone app's own split across `main_window.py` + the variable-list/targets mixins.

- **`vstarget/settings.py` and `vstarget/settings_dialog.py` added.** A `QSettings` store under the `Galileo` organisation for the API key, observer code, site, section selection, capture defaults, session block options and working directory, plus the tabbed dialog behind the panel's Settings button. On first use the store seeds itself from the standalone VSTarget application's own settings if present, so an existing user's API key, site and defaults carry over rather than starting blank.

- **`PlanStore` added to `vstarget/planning/database.py`.** SQLite persistence for the Observation Targets table — the plan and its row order survive a restart ("N target(s) restored from previous session"), autosaved on every edit. Lives under Galileo's own data directory via `galileo.platform.get_data_dir()` rather than inventing a path. Separate from the existing `PlanDatabase`, which persists the planner service's `ObservationPlan` objects.

- **`AAVSOTarget`, `ObservingTarget`, `SECTION_CODES`, `SECTION_NAMES` and `TELESCOPE_PRESETS` added to `vstarget/planning/models.py`**, alongside the planner service's existing reduced `AavsoTarget`/`ObservationPlan`. The full Target Tool record is what the variable list sorts, filters and tooltips; `ObservingTarget` pairs one with the per-target capture parameters.

- **`AAVSOClient` and `FetchTargetsThread` added to `vstarget/planning/aavso_client.py`** — the Target Tool v1 `/targets` call (section selection, site-based observability filtering, HTTP Basic auth) and the `QThread` wrapper that keeps a download off the UI thread, with the specific 401/429/410 messages the standalone app gave. The thread class is built lazily so the module still imports without PySide6 present.

- **Exposure-calibration model added to `vstarget/analysis/exposure.py`** — `ExposureCalibration`, `normalize_telescope`, `ExposureSuggestion` and `suggest_exposure`, which the panel's Suggest Exposures from Calibration button needs. Sizes each target's interval for its faint end at the default S/N, hard-capped so comparison stars never saturate, and warns when the bright end could. Measuring a calibration from an image remains an analysis-panel job, so the button reports when none is stored yet.

- **`TC-VST-100` test added** covering RA ordering, one Image block per filter with the right count/exposure/binning, optional blocks staying off unless asked for, and a ragged plan being reported by the validator.

- **`README.md` rewritten to document the CI/CD pipeline.** New sections: repo layout diagram, "How distribution works" flowchart (push → CI → `plugins.json` → Marketplace), updated "Building plugins" covering both CI and local use of `build_plugins.py`, `plugins.json` format reference, and updated "Writing a new plugin" step 6 covering CI-based distribution. Package layout updated to include `ui.py`, `build_zip.py`, and `dist/`.

- **`build_plugins.py` added at the repo root** — generic builder that discovers all plugin directories (any subdirectory containing `plugin.toml`), builds a distribution ZIP for each, and updates the shared `plugins.json` index. Triggered by CI on every push; also usable locally (`python build_plugins.py` or `python build_plugins.py <name>`).

- **`.github/workflows/build-plugin.yml` added** — GitHub Actions workflow that runs `build_plugins.py` on every push to `main` touching `*/plugin.toml` or `*/**/*.py`, then commits the updated ZIPs and `plugins.json` back to the branch.

- **`build_zip.py` converted to a convenience shim.** Delegates to the new repo-level `build_plugins.py`; run `python build_zip.py` from within `vstarget/` as before for local dev. The actual packaging logic now lives in `../build_plugins.py` so it is shared by all plugins in the repo. Run `python build_zip.py` from the repo root to produce `dist/galileo-plugin-vstarget-<version>.zip`, ready to install via Options > Plugins > Install from file or the Marketplace. Reads the version from `plugin.toml`, bundles `plugin.toml` at the archive root plus every `.py` under `vstarget/` (excluding `__pycache__`), and accepts an optional output directory argument.

- **`vstarget/ui.py` — Qt panel pages for both plugin sub-panels.** `build_vst_page()` returns a Variable Star Planning widget with AAVSO target download (by observer section), a filterable target table, and an observation plan builder with ACP script export. `build_vst_analysis_page()` returns a VS Analysis widget with FITS folder selection, photometry parameters, a results table, and AAVSO report export. `VSTPlugin.build_page()` and `VSTAnalysisPlugin.build_page()` in `vstarget/__init__.py` now call these builders instead of returning `None`, so the Science sub-panels show real content rather than a generic placeholder.

- **Initial standalone release.** All code migrated from `galileo/plugins/vstarget/` in the main Galileo repository. Internal imports rewritten from `galileo.plugins.vstarget.*` to `vstarget.*`; `entry_point` in `plugin.toml` set to `"vstarget"` so the package installs correctly as a top-level module via `PluginManager.install()`. Both test suites (`test_vst.py` / `test_vst_an.py`) migrated here with matching import updates. `pyproject.toml` added for `pip install -e ".[test]"` development workflow.
### Fixed

- **AAVSO WebObs Extended-format report emitted 16 fields in the wrong order (`VST-AN-050`).** The format is strictly positional — `NAME,DATE,MAG,MERR,FILT,TRANS,MTYPE,CNAME,CMF,KNAME,KMF,AMASS,GROUP,CHART,NOTES` — and the port had produced `R Leo,...,V,,127,134,,ENSEMBLE,,na,,,,TRANS=NO`: an extra sixteenth field, `TRANS` left blank while the real transform flag was tacked onto the end as `TRANS=NO`, the comparison star sitting in `MTYPE`, the check star in `CNAME`, `ENSEMBLE` in `KNAME`, and blanks where the format requires the literal `na`. Every value from field 6 onward was in the wrong column, so WebObs would have mis-ingested or rejected the submission. The writer now emits exactly fifteen fields in order, with `na` for anything absent, a `#NAME,DATE,…` field-name comment line, and `#OBSCODE` filled from the observer code configured in Settings — WebObs rejects a submission without one, and the header had been shipping an empty `#OBSCODE=`.

- **The VSP chart ID is now actually reported.** `PhotometryResult` gained `chart_id`, `check_mag`, `airmass` and `notes`, and `run_photometry` records the chart its comparison magnitudes came from, so the `CHART` field carries the real ID instead of the hardcoded `na` it previously always wrote. `run_photometry` also now names `ENSEMBLE` as the comparison rather than labelling an ensemble measurement with whichever comparison star happened to be first in the list.

- **`TC-VST-AN-050` strengthened.** The existing assertion (`"#TYPE=EXTENDED" in content or "R Leo" in content`) passed no matter how the fields were arranged, which is why the layout defect survived. A second test now pins the field count and asserts every field's value by name, plus that absent values render as `na` and never as blanks.

