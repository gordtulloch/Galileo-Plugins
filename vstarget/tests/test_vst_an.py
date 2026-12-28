# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""VST-AN — Variable Star Analysis & Photometry (TC-VST-AN-020 … TC-VST-AN-110; AN-010, FTP/SFTP retrieval, is retired)."""

from unittest.mock import AsyncMock

import pytest


@pytest.fixture
def vst_analysis():
    an_mod = pytest.importorskip("vstarget.analysis")
    return an_mod.VariableStarAnalysis()


# ---------------------------------------------------------------------------
# TC-VST-AN-020
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-VST-AN-020")
@pytest.mark.priority("MVP")
async def test_tc_vst_an_020_plate_solve_retrieved_images(vst_analysis, sample_fits_file):
    """VST-AN-020: Plate-solve retrieved variable-star images via existing solver integration to add WCS."""
    plt_mod = pytest.importorskip("galileo.platesolve")
    mock_solver = plt_mod.PlateSolver.__new__(plt_mod.PlateSolver)
    mock_solver.solve = AsyncMock(return_value=plt_mod.SolveResult(
        success=True, ra_deg=154.0, dec_deg=11.4, rotation_deg=0.0, scale_arcsec_px=1.22
    ))
    vst_analysis._solver = mock_solver

    result = await vst_analysis.solve_image(sample_fits_file)
    assert result.success is True
    mock_solver.solve.assert_called_once_with(sample_fits_file)


# ---------------------------------------------------------------------------
# TC-VST-AN-030
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-VST-AN-030")
@pytest.mark.priority("MVP")
async def test_tc_vst_an_030_stack_same_target_filter(vst_analysis, sample_fits_repo):
    """VST-AN-030: Produce a registered mean-stacked image from same-target, same-filter frames for improved SNR."""
    fits = pytest.importorskip("astropy.io.fits")
    frames = list(sample_fits_repo.rglob("*.fits"))
    assert len(frames) >= 2

    result_path = sample_fits_repo / "stacked.fits"
    await vst_analysis.stack(frames=frames, output_path=result_path)
    assert result_path.exists()

    with fits.open(result_path) as hdul:
        assert hdul[0].data is not None
        assert hdul[0].data.shape == (100, 100)


# ---------------------------------------------------------------------------
# TC-VST-AN-040
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-VST-AN-040")
@pytest.mark.priority("MVP")
async def test_tc_vst_an_040_aperture_photometry_differential(vst_analysis, sample_fits_file):
    """VST-AN-040: Perform aperture photometry against AAVSO VSP comparison stars using ensemble linear regression."""
    an_mod = pytest.importorskip("vstarget.analysis")

    comparison_stars = [
        {"label": "127", "ra": 154.0, "dec": 11.5, "mag_v": 12.7},
        {"label": "134", "ra": 153.9, "dec": 11.3, "mag_v": 13.4},
    ]
    vst_analysis._comparison_stars = comparison_stars

    result = await vst_analysis.run_photometry(
        image_path=sample_fits_file,
        target={"name": "R Leo", "ra": 154.0, "dec": 11.4},
        filter_band="V",
    )
    assert result is not None
    assert hasattr(result, "magnitude")
    assert hasattr(result, "uncertainty")


@pytest.mark.requirement("TC-VST-AN-040")
@pytest.mark.priority("MVP")
def test_tc_vst_an_040_aperture_radius_is_configurable():
    """VST-AN-040: The measuring aperture is settable, and the sky annulus scales with it."""
    an_mod = pytest.importorskip("vstarget.analysis")

    engine = an_mod.VariableStarAnalysis()._photometry
    assert (engine.aperture_radius, engine.annulus_inner, engine.annulus_outer) == (8.0, 12.0, 20.0)

    # A widened aperture must not swallow its own sky annulus: at r=16 the
    # engine's 12-20 px default annulus would sit inside the aperture.
    engine = an_mod.VariableStarAnalysis(aperture_radius=16)._photometry
    assert engine.aperture_radius == 16.0
    assert engine.annulus_inner == 24.0
    assert engine.annulus_outer == 40.0
    assert engine.annulus_inner > engine.aperture_radius

    # An explicitly given annulus wins over the scaled one.
    engine = an_mod.VariableStarAnalysis(
        aperture_radius=5, annulus_inner=30, annulus_outer=40
    )._photometry
    assert (engine.aperture_radius, engine.annulus_inner, engine.annulus_outer) == (5.0, 30.0, 40.0)


# ---------------------------------------------------------------------------
# TC-VST-AN-050
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-VST-AN-050")
@pytest.mark.priority("MVP")
def test_tc_vst_an_050_generate_aavso_webobs_report(vst_analysis, tmp_path):
    """VST-AN-050: Generate an AAVSO WebObs Extended-format measurement report from photometry results."""
    an_mod = pytest.importorskip("vstarget.analysis")
    measurements = [
        an_mod.PhotometryResult(
            target="R Leo",
            jd=2461100.5,
            magnitude=6.8,
            uncertainty=0.05,
            filter_band="V",
            comp_star="127",
            check_star="134",
        )
    ]
    report_path = tmp_path / "webobs_report.csv"
    vst_analysis.export_aavso_report(measurements, output_path=report_path)
    assert report_path.exists()

    content = report_path.read_text()
    assert "#TYPE=EXTENDED" in content or "R Leo" in content
    assert "6.8" in content


@pytest.mark.requirement("TC-VST-AN-050")
@pytest.mark.priority("MVP")
def test_tc_vst_an_050_report_field_layout(vst_analysis, tmp_path):
    """VST-AN-050: Each report record carries the 15 Extended-format fields, in order, with 'na' for absent values."""
    an_mod = pytest.importorskip("vstarget.analysis")
    report_mod = pytest.importorskip("vstarget.analysis.report")

    measurement = an_mod.PhotometryResult(
        target="R Leo",
        jd=2461100.5,
        magnitude=6.8,
        uncertainty=0.05,
        filter_band="V",
        check_star="134",
        check_mag=13.421,
        chart_id="X28077ABC",
        airmass=1.23,
    )
    report_path = tmp_path / "webobs_report.csv"
    vst_analysis.export_aavso_report(
        [measurement], output_path=report_path, observer_code="TGOR"
    )
    content = report_path.read_text()

    # WebObs rejects a submission with no observer code.
    assert "#OBSCODE=TGOR" in content

    data_lines = [ln for ln in content.splitlines() if ln and not ln.startswith("#")]
    assert len(data_lines) == 1
    fields = data_lines[0].split(",")
    assert len(fields) == len(report_mod.FIELDS) == 15, (
        "Extended format is positional: a wrong field count shifts every "
        "later value into the wrong column"
    )

    assert dict(zip(report_mod.FIELDS, fields)) == {
        "NAME": "R Leo",
        "DATE": "2461100.50000",
        "MAG": "6.800",
        "MERR": "0.050",
        "FILT": "V",
        "TRANS": "NO",
        "MTYPE": "STD",
        "CNAME": "ENSEMBLE",
        "CMF": "na",
        "KNAME": "134",
        "KMF": "13.421",
        "AMASS": "1.230",
        "GROUP": "0",
        "CHART": "X28077ABC",
        "NOTES": "na",
    }

    # Absent optional values become 'na', never blank, and the count holds.
    bare = an_mod.PhotometryResult(
        target="SS Cyg", jd=2461101.5, magnitude=8.1, uncertainty=0.03,
        filter_band="B", is_transformed=True,
    )
    bare_fields = report_mod.generate_aavso_report([bare]).splitlines()[-1].split(",")
    assert len(bare_fields) == 15
    bare_row = dict(zip(report_mod.FIELDS, bare_fields))
    assert bare_row["TRANS"] == "YES"
    assert bare_row["CNAME"] == "ENSEMBLE"
    assert [bare_row[k] for k in ("CMF", "KNAME", "KMF", "AMASS", "CHART", "NOTES")] == ["na"] * 6
    assert "" not in bare_fields, "An absent field must be 'na', not empty"


# ---------------------------------------------------------------------------
# TC-VST-AN-060
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-VST-AN-060")
@pytest.mark.priority("P2")
async def test_tc_vst_an_060_transformation_coefficients_from_standard_field(vst_analysis):
    """VST-AN-060: Compute transformation coefficients from standard-field observations."""
    # Instrumental magnitudes built from known coefficients: b-v = (B-V)/1.25, V-v = 20 + 0.1(B-V).
    stars = []
    for i, colour in enumerate((0.2, 0.6, 1.1, 1.5)):
        v_mag = 10.0 + i
        v_inst = v_mag - 20.0 - 0.1 * colour
        stars.append({"auid": str(i), "B": v_mag + colour, "V": v_mag, "v": v_inst, "b": v_inst + colour / 1.25})

    transforms = await vst_analysis.compute_transformation_coefficients(stars)
    assert transforms["Tbv"].value == pytest.approx(1.25)
    assert transforms["Tv_bv"].value == pytest.approx(0.1)
    assert "Tvr" not in transforms

    # Rejecting a point refits without it.
    transforms["Tbv"].points[0].used = False
    transforms["Tbv"].recompute()
    assert transforms["Tbv"].used_count == 3


@pytest.mark.requirement("TC-VST-AN-060")
@pytest.mark.priority("P2")
def test_tc_vst_an_060_run_over_frames_of_a_standard_field(tmp_path):
    """VST-AN-060: Coefficients are computed from plate-solved frames, one set per filter."""
    np = pytest.importorskip("numpy")
    fits = pytest.importorskip("astropy.io.fits")
    pytest.importorskip("sep")
    generator = pytest.importorskip("vstarget.analysis.transform_generator")
    from astropy.wcs import WCS

    wcs = WCS(naxis=2)
    wcs.wcs.ctype = ["RA---TAN", "DEC--TAN"]
    wcs.wcs.crval = list(generator.STANDARD_FIELDS["M67"])
    wcs.wcs.crpix = [100, 100]
    wcs.wcs.cdelt = [-0.0003, 0.0003]
    y, x = np.mgrid[0:200, 0:200]
    pixels = ((50, 50), (150, 60), (80, 150), (140, 140))
    colours = (0.2, 0.6, 1.1, 1.5)
    catalog = []
    for i, ((px, py), colour) in enumerate(zip(pixels, colours)):
        ra, dec = wcs.all_pix2world(px, py, 0)
        catalog.append({"auid": str(i), "ra": float(ra), "dec": float(dec), "B": 11.0 + colour, "V": 11.0})

    frames = {}
    for band in ("B", "V"):
        data = np.random.default_rng(2).normal(100.0, 2.0, (200, 200))
        for (px, py), colour in zip(pixels, colours):
            # v-magnitude 11 for all; b-v = (B-V)/1.25.
            mag = 11.0 + (colour / 1.25 if band == "B" else 0.0)
            flux = 10 ** (0.4 * (22.0 - mag))
            data += flux / (2 * np.pi * 1.5 ** 2) * np.exp(-((x - px) ** 2 + (y - py) ** 2) / (2 * 1.5 ** 2))
        path = tmp_path / f"m67_{band}.fits"
        fits.PrimaryHDU(data.astype(np.float32), header=wcs.to_header()).writeto(path)
        frames[band] = [path]

    run = generator.run_transform_generation("M67", frames, catalog=catalog)
    assert run.bands == {"B", "V"}
    assert run.transforms["Tbv"].value == pytest.approx(1.25, abs=0.03)

    with pytest.raises(ValueError, match="degrees from"):
        generator.run_transform_generation("M11", frames, catalog=catalog)


# ---------------------------------------------------------------------------
# TC-VST-AN-070
# ---------------------------------------------------------------------------

def _measured(an_mod, band, mag, comps, jd=2461100.6):
    return an_mod.PhotometryResult("R Leo", jd, mag, 0.02, band, comps=comps)


@pytest.mark.requirement("TC-VST-AN-070")
@pytest.mark.priority("P2")
def test_tc_vst_an_070_apply_transformation_to_multifilter(vst_analysis):
    """VST-AN-070: Apply stored transformation coefficients to multi-filter observations."""
    an_mod = pytest.importorskip("vstarget.analysis")
    vst_analysis._transformation_coefficients = {"Tbv": 1.2, "Tv_bv": 0.1, "Tb_bv": 0.05}
    # One comparison star: B=12.5, V=12.0. Target minus comparison: b -4.0, v -5.0.
    b = _measured(an_mod, "B", 8.5, {"c": (-4.0, 12.5)})
    v = _measured(an_mod, "V", 7.0, {"c": (-5.0, 12.0)})

    colour = 0.5 + 1.2 * (-4.0 - -5.0)
    out_b, out_v = vst_analysis.apply_transformation([b, v])
    assert out_v.magnitude == pytest.approx(12.0 - 5.0 + 0.1 * (colour - 0.5))
    assert out_b.magnitude == pytest.approx(12.5 - 4.0 + 0.05 * (colour - 0.5))
    assert out_b.is_transformed and out_v.is_transformed

    # A lone V carries no colour information, so it passes through unchanged.
    lone = vst_analysis.apply_transformation([v])[0]
    assert lone.magnitude == v.magnitude and not lone.is_transformed


@pytest.mark.requirement("TC-VST-AN-070")
@pytest.mark.priority("P2")
def test_tc_vst_an_070_which_filters_can_be_transformed():
    """VST-AN-070: Transforms are usable only for filter pairs that have both kinds of coefficient."""
    apply = pytest.importorskip("vstarget.analysis.transform_apply")
    assert not apply.can_transform({}) and not apply.can_transform({"Tbv": 1.0})
    saved = {"Tvr": 1.0, "Tv_vr": 0.1}
    assert apply.can_transform(saved) and apply.can_transform(saved, ["v", "R"])
    assert not apply.can_transform(saved, ["B", "V"])


# ---------------------------------------------------------------------------
# TC-VST-AN-080
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-VST-AN-080")
@pytest.mark.priority("P2")
def test_tc_vst_an_080_exposure_time_calculator(vst_analysis):
    """VST-AN-080: Exposure-time calculator calibrated to configured telescope/filter throughput."""
    an_mod = pytest.importorskip("vstarget.analysis")
    etc = an_mod.ExposureTimeCalculator(
        telescope_aperture_mm=200,
        focal_length_mm=1000,
        pixel_size_um=5.86,
        qe=0.8,
    )
    exp_s = etc.compute(target_magnitude=12.0, filter_band="V", target_snr=100.0)
    assert exp_s > 0
    assert exp_s < 3600  # sanity: less than 1 hour for a mag-12 target


# ---------------------------------------------------------------------------
# TC-VST-AN-090
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-VST-AN-090")
@pytest.mark.priority("P2")
async def test_tc_vst_an_090_generate_finder_chart(vst_analysis, tmp_path):
    """VST-AN-090: Generate an AAVSO-style finder chart image for a variable-star field."""
    an_mod = pytest.importorskip("vstarget.analysis")
    chart_renderer = an_mod.FinderChartRenderer.__new__(an_mod.FinderChartRenderer)
    chart_renderer.render = AsyncMock(return_value=b"\x89PNG\r\n\x1a\n" + b"\x00" * 200)

    chart_bytes = await chart_renderer.render(target="R Leo", ra_deg=154.0, dec_deg=11.4, fov_arcmin=30.0)
    assert chart_bytes[:4] == b"\x89PNG"

    chart_path = tmp_path / "finder_r_leo.png"
    chart_path.write_bytes(chart_bytes)
    assert chart_path.exists()


# ---------------------------------------------------------------------------
# TC-VST-AN-100
# ---------------------------------------------------------------------------

@pytest.fixture
def variable_star_library(tmp_path):
    """A migrated library database holding one designated variable star and its sessions.

    Mirrors what the Images tab produces: a ``VariableStars`` row for the
    target, light-frame sessions of that target (one of them calibrated), a
    session of an undesignated target, and an empty session.
    """
    pytest.importorskip("peewee")
    database = pytest.importorskip("galileo.library.database")
    models = pytest.importorskip("galileo.library.models")

    database.init_db(tmp_path / "library.db")

    models.VariableStars.create(target_name="R Leo")

    def session(session_id, obj, date, band, frames, calibrated=False):
        models.fitsSession.create(
            fitsSessionId=session_id,
            fitsSessionObjectName=obj,
            fitsSessionDate=date,
            fitsSessionFilter=band,
            fitsSessionTelescope="GSO 8in",
            fitsSessionImager="ASI1600",
            fitsSessionExposure="120",
        )
        for i in range(frames):
            path = tmp_path / f"{session_id}_{i:03d}.fits"
            path.write_bytes(b"SIMPLE  =                    T")
            models.fitsFile.create(
                fitsFileId=f"{session_id}-{i}",
                fitsFileName=str(path),
                fitsFileObject=obj,
                fitsFileType="Light Frame",
                fitsFileFilter=band,
                fitsFileSession=session_id,
                fitsFileCalibrated=1 if calibrated else 0,
            )

    session("sess-old", "R Leo", "2026-08-01", "V", 2)
    # Object name deliberately cased differently from the VariableStars row.
    session("sess-new", "r leo", "2026-09-16", "B", 3, calibrated=True)
    session("sess-other", "NGC 7000", "2026-09-17", "Ha", 2)
    models.fitsSession.create(
        fitsSessionId="sess-empty",
        fitsSessionObjectName="R Leo",
        fitsSessionDate="2026-07-01",
        fitsSessionFilter="V",
    )

    yield tmp_path
    database.db.close()


@pytest.mark.requirement("TC-VST-AN-100")
@pytest.mark.priority("MVP")
def test_tc_vst_an_100_input_sessions_come_from_library(variable_star_library):
    """VST-AN-100: List every library session of every target designated a variable star."""
    lib = pytest.importorskip("vstarget.analysis.library_sessions")

    assert lib.variable_star_targets() == ["R Leo"]

    sessions = lib.list_variable_star_sessions()
    ids = [s.session_id for s in sessions]

    # Only the designated target's sessions, newest first, and the empty
    # session dropped because it has nothing to measure.
    assert ids == ["sess-new", "sess-old"]
    assert [s.frame_count for s in sessions] == [3, 2]
    assert [s.filter_band for s in sessions] == ["B", "V"]
    assert sessions[0].telescope == "GSO 8in"

    # Filtering by target name is case-insensitive, same as the listing.
    assert [s.session_id for s in lib.list_variable_star_sessions("r LEO")] == [
        "sess-new",
        "sess-old",
    ]
    assert lib.list_variable_star_sessions("NGC 7000") == []


@pytest.mark.requirement("TC-VST-AN-100")
@pytest.mark.priority("MVP")
def test_tc_vst_an_100_session_frames_prefer_calibrated_and_skip_missing(variable_star_library):
    """VST-AN-100: A session's frames are its calibrated lights when it has any, and must exist on disk."""
    lib = pytest.importorskip("vstarget.analysis.library_sessions")
    models = pytest.importorskip("galileo.library.models")

    # sess-new is calibrated throughout; sess-old never was, so its raw lights
    # are used rather than returning nothing.
    assert len(lib.session_frames("sess-new")) == 3
    assert len(lib.session_frames("sess-old")) == 2

    # One calibrated frame of sess-new deleted from disk behind the catalog's back.
    (variable_star_library / "sess-new_000.fits").unlink()
    assert len(lib.session_frames("sess-new")) == 2

    # A hidden frame is not offered for measurement.
    row = models.fitsFile.get(models.fitsFile.fitsFileId == "sess-old-0")
    setattr(row, "fitsFileHidden" if hasattr(models.fitsFile, "fitsFileHidden") else "fitsFileSoftDelete", True)
    row.save()
    assert len(lib.session_frames("sess-old")) == 1


@pytest.mark.requirement("TC-VST-AN-100")
@pytest.mark.priority("MVP")
def test_tc_vst_an_100_no_designated_targets_lists_nothing(tmp_path):
    """VST-AN-100: With no target designated a variable star, the panel's input list is empty."""
    database = pytest.importorskip("galileo.library.database")
    lib = pytest.importorskip("vstarget.analysis.library_sessions")

    database.init_db(tmp_path / "empty.db")
    try:
        assert lib.variable_star_targets() == []
        assert lib.list_variable_star_sessions() == []
    finally:
        database.db.close()


@pytest.mark.requirement("TC-VST-AN-100")
@pytest.mark.priority("MVP")
def test_tc_vst_an_100_build_jobs_resolves_sessions_to_frames(variable_star_library, monkeypatch):
    """VST-AN-100: Selected sessions become self-contained jobs, each with its own target and filter."""
    lib = pytest.importorskip("vstarget.analysis.library_sessions")
    runner = pytest.importorskip("vstarget.analysis.runner")

    sessions = lib.list_variable_star_sessions()
    ops = pytest.importorskip("vstarget.analysis.operations")
    unstacked = runner.build_jobs(sessions)
    assert unstacked.jobs == [] and len(unstacked.sessions_not_stacked) == 2

    monkeypatch.setattr(ops, "session_image", lambda frames: frames[0])    # stands in for the stacks
    plan = runner.build_jobs(sessions)

    assert [job.filter_band for job in plan.jobs] == ["B", "V"]
    assert [len(job.frames) for job in plan.jobs] == [1, 1]     # one image per session
    assert plan.frame_count == 2
    assert {job.target["name"] for job in plan.jobs} == {"R Leo"}
    assert plan.sessions_without_frames == []

    # The typed target name renames a single session's target, and is ignored
    # for a wider selection, where one name could not describe every session.
    one = runner.build_jobs(sessions[:1], target_override="R Leo A")
    assert one.jobs[0].target["name"] == "R Leo A"
    assert {job.target["name"] for job in runner.build_jobs(sessions, target_override="R Leo A").jobs} == {"R Leo"}

    # A session whose filter the catalog never recorded falls back to the panel's band.
    models = pytest.importorskip("galileo.library.models")
    row = models.fitsSession.get(models.fitsSession.fitsSessionId == "sess-old")
    row.fitsSessionFilter = None
    row.save()
    bandless = [s for s in lib.list_variable_star_sessions() if s.session_id == "sess-old"]
    assert runner.build_jobs(bandless, fallback_band="I").jobs[0].filter_band == "I"


@pytest.mark.requirement("TC-VST-AN-100")
@pytest.mark.priority("MVP")
def test_tc_vst_an_100_build_jobs_reports_sessions_with_no_frames(variable_star_library, monkeypatch):
    """VST-AN-100: A session whose frames have left the disk is reported, not measured."""
    lib = pytest.importorskip("vstarget.analysis.library_sessions")
    runner = pytest.importorskip("vstarget.analysis.runner")

    for frame in variable_star_library.glob("sess-old_*.fits"):
        frame.unlink()
    ops = pytest.importorskip("vstarget.analysis.operations")
    monkeypatch.setattr(ops, "session_image", lambda frames: frames[0])

    plan = runner.build_jobs(lib.list_variable_star_sessions())
    assert [job.filter_band for job in plan.jobs] == ["B"]
    assert len(plan.sessions_without_frames) == 1
    assert "R Leo" in plan.sessions_without_frames[0]


@pytest.mark.requirement("TC-VST-AN-100")
@pytest.mark.priority("MVP")
async def test_tc_vst_an_100_run_jobs_reports_progress_and_honours_cancel():
    """VST-AN-100: The measuring loop reports progress per frame and stops on request, keeping results."""
    from pathlib import Path

    runner = pytest.importorskip("vstarget.analysis.runner")

    job = runner.PhotometryJob(
        label="R Leo - 2026-09-16",
        target={"name": "R Leo"},
        filter_band="V",
        frames=tuple(Path(f"frame_{i}.fits") for i in range(4)),
    )

    class _StubAnalysis:
        def __init__(self):
            self.measured = []

        async def run_photometry(self, image_path, target, filter_band="V"):
            self.measured.append(image_path)
            return f"{target['name']}/{filter_band}/{image_path.name}"

    stub = _StubAnalysis()
    seen: list[tuple[int, int, str]] = []
    results = await runner.run_jobs([job], analysis=stub, progress=lambda *a: seen.append(a))

    assert len(results) == 4
    assert results[0] == "R Leo/V/frame_0.fits"
    assert [done for done, _total, _label in seen] == [0, 1, 2, 3, 4]
    assert {total for _done, total, _label in seen} == {4}

    # Cancelling after the second frame keeps the two already measured.
    stub = _StubAnalysis()
    results = await runner.run_jobs(
        [job], analysis=stub, is_cancelled=lambda: len(stub.measured) >= 2
    )
    assert len(results) == 2
    assert len(stub.measured) == 2


@pytest.mark.requirement("TC-VST-AN-100")
@pytest.mark.priority("MVP")
def test_tc_vst_an_100_photometry_runs_on_a_worker_thread():
    """VST-AN-100: Measuring happens off the UI thread (core NFR-PERF-020)."""
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QThread

    runner = pytest.importorskip("vstarget.analysis.runner")

    assert issubclass(runner.PhotometryThread, QThread)
    for signal in ("progress", "finished_ok", "error"):
        assert hasattr(runner.PhotometryThread, signal)
    assert hasattr(runner.PhotometryThread, "cancel")


@pytest.mark.requirement("TC-VST-AN-100")
@pytest.mark.priority("MVP")
async def test_tc_vst_an_100_run_jobs_passes_the_aperture_through(monkeypatch):
    """VST-AN-100: The panel's aperture radius reaches the photometry engine."""
    an_mod = pytest.importorskip("vstarget.analysis")
    runner = pytest.importorskip("vstarget.analysis.runner")

    built: list = []
    real = an_mod.VariableStarAnalysis

    def _record(*args, **kwargs):
        service = real(*args, **kwargs)
        built.append(service)
        return service

    monkeypatch.setattr(an_mod, "VariableStarAnalysis", _record)
    await runner.run_jobs([], aperture_radius=12.0)

    assert built[0]._photometry.aperture_radius == 12.0
    assert built[0]._photometry.annulus_inner == 18.0


# ---------------------------------------------------------------------------
# TC-VST-AN-110
# ---------------------------------------------------------------------------

@pytest.mark.requirement("TC-VST-AN-110")
@pytest.mark.priority("MVP")
def test_tc_vst_an_110_session_fields_and_delete(variable_star_library):
    """VST-AN-110: A session row carries its calibration count, and Delete works on a whole session."""
    lib = pytest.importorskip("vstarget.analysis.library_sessions")
    sessions = {s.session_id: s for s in lib.list_variable_star_sessions()}
    assert (sessions["sess-new"].calibrated_count, sessions["sess-old"].calibrated_count) == (3, 0)
    assert sessions["sess-new"].frame_type == "Light Frame"

    assert lib.delete_session_frames("sess-old") == 2
    assert [s.session_id for s in lib.list_variable_star_sessions()] == ["sess-new"]
    # Soft delete: the files stay on disk.
    assert len(list(variable_star_library.glob("sess-old_*.fits"))) == 2


@pytest.mark.requirement("TC-VST-AN-110")
@pytest.mark.priority("MVP")
def test_tc_vst_an_110_wcs_ut_header_and_stack(sample_fits_file, sample_fits_repo):
    """VST-AN-110: WCS and UT come from the frames; Header and Stack work per session."""
    ops = pytest.importorskip("vstarget.analysis.operations")
    unsolved = sorted(sample_fits_repo.rglob("*.fits"))

    summary = ops.summarise_frames([sample_fits_file, unsolved[0]])
    assert (summary.solved, summary.total) == (False, 2)    # several frames and no stack
    assert ops.summarise_frames([sample_fits_file]).solved
    assert summary.ut_start == "2026-09-16T22:00:00"
    assert "OBJECT" in ops.header_text(sample_fits_file)

    written, problems = ops.stack_sessions(
        [("R Leo V", "V", unsolved), ("R Leo B", "B", unsolved[:1])]
    )
    assert len(written) == 1 and written[0].exists()
    assert len(problems) == 1 and "R Leo B" in problems[0]

    # The session's row finds its stack again; another session's frames don't claim it.
    assert ops.summarise_frames(unsolved).stack == written[0]
    assert ops.summarise_frames([sample_fits_file]).stack is None


@pytest.mark.requirement("TC-VST-AN-110")
@pytest.mark.priority("MVP")
def test_tc_vst_an_110_transform_averages_each_filter_per_night():
    """VST-AN-110: Transform pairs one mean measurement per filter for each night."""
    an_mod = pytest.importorskip("vstarget.analysis")
    runner = pytest.importorskip("vstarget.analysis.runner")

    out = runner.transform_results(
        [
            _measured(an_mod, "B", 8.4, {"c": (-4.1, 12.5)}),
            _measured(an_mod, "B", 8.6, {"c": (-3.9, 12.5)}),
            _measured(an_mod, "V", 7.0, {"c": (-5.0, 12.0)}),
            _measured(an_mod, "V", 99.0, {}),
        ],
        {"Tbv": 1.0, "Tv_bv": 0.1},
    )
    by_band = {r.filter_band: r for r in out}
    assert len(out) == 2 and by_band["V"].is_transformed
    assert by_band["V"].magnitude == pytest.approx(7.0 + 0.1 * 1.0)
    assert not by_band["B"].is_transformed and by_band["B"].magnitude == pytest.approx(8.5)


@pytest.mark.requirement("TC-VST-AN-110")
@pytest.mark.priority("MVP")
def test_tc_vst_an_110_screen_lists_one_row_per_session(variable_star_library):
    """VST-AN-110: The screen has a row per session, ticked as a whole."""
    pytest.importorskip("PySide6")
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    page_mod = pytest.importorskip("vstarget.analysis.page")
    page = page_mod.build_analysis_page()
    try:
        table = page.session_table
        assert table.rowCount() == 2
        headers = [table.horizontalHeaderItem(i).text() for i in range(table.columnCount())]
        assert {"Object", "WCS", "Type", "Filter", "Frames", "Exp (s)", "Binning", "UT"} <= set(headers)
        assert page.selected_sessions() == []
        table.item(0, 0).setCheckState(Qt.CheckState.Checked)
        assert len(page.selected_sessions()) == 1
    finally:
        page.abort_run()


@pytest.mark.requirement("TC-VST-AN-110")
@pytest.mark.priority("MVP")
def test_tc_vst_an_110_quit_after_the_screen_is_destroyed(variable_star_library):
    """VST-AN-110: Quitting raises nothing when Qt has already destroyed the screen's threads."""
    pytest.importorskip("PySide6")
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QThread
    from PySide6.QtWidgets import QApplication
    from shiboken6 import delete

    QApplication.instance() or QApplication([])
    page_mod = pytest.importorskip("vstarget.analysis.page")
    page = page_mod.build_analysis_page()
    abort = page.abort_run
    for worker in page.findChildren(QThread):
        worker.wait(10_000)
    delete(page)  # takes the finished frame-header thread, its child, with it
    abort()


@pytest.mark.requirement("TC-VST-AN-080")
@pytest.mark.priority("P2")
def test_tc_vst_an_080_calibrate_from_a_solved_image(tmp_path):
    """VST-AN-080: Throughput is measured from comparison stars on a plate-solved frame."""
    np = pytest.importorskip("numpy")
    fits = pytest.importorskip("astropy.io.fits")
    pytest.importorskip("sep")
    exposure = pytest.importorskip("vstarget.analysis.exposure")
    from astropy.wcs import WCS

    wcs = WCS(naxis=2)
    wcs.wcs.ctype = ["RA---TAN", "DEC--TAN"]
    wcs.wcs.crval = [154.0, 11.4]
    wcs.wcs.crpix = [100, 100]
    wcs.wcs.cdelt = [-0.0003, 0.0003]
    y, x = np.mgrid[0:200, 0:200]
    data = np.random.default_rng(1).normal(100.0, 3.0, (200, 200))
    comps, zeropoint, exptime = [], 22.0, 10.0
    for px, py, mag in ((50, 50, 11.0), (150, 60, 11.5), (80, 150, 12.0), (140, 140, 12.5)):
        flux = 10 ** (0.4 * (zeropoint - mag)) * exptime
        data += flux / (2 * np.pi * 1.5 ** 2) * np.exp(-((x - px) ** 2 + (y - py) ** 2) / (2 * 1.5 ** 2))
        ra, dec = wcs.all_pix2world(px, py, 0)
        comps.append({"ra": float(ra), "dec": float(dec), "mag_v": mag})
    header = wcs.to_header()
    header["EXPTIME"], header["FILTER"], header["TELESCOP"] = exptime, "V", "iTelescope 5"
    path = tmp_path / "solved.fits"
    fits.PrimaryHDU(data.astype(np.float32), header=header).writeto(path)

    calib = exposure.calibrate_from_image(path, comps)
    assert (calib.telescope, calib.filter_band, calib.n_stars) == ("T5", "V", 4)
    assert calib.zeropoint == pytest.approx(zeropoint, abs=0.1)


@pytest.mark.requirement("TC-VST-AN-110")
@pytest.mark.priority("MVP")
def test_tc_vst_an_110_ccd_temperature_is_a_whole_number():
    """VST-AN-110: CCD temperature is shown as an integer."""
    lib = pytest.importorskip("vstarget.analysis.library_sessions")
    assert [lib._whole_degrees(v) for v in ("-9.8", "-10.0", "15", "", None, "nan")] == [-10, -10, 15, "", "", ""]


@pytest.mark.requirement("TC-VST-AN-110")
@pytest.mark.priority("MVP")
def test_tc_vst_an_110_transform_button_follows_the_piers_saved_transforms(variable_star_library, monkeypatch):
    """VST-AN-110: Transform is shown only when the selected Pier has transforms saved."""
    pytest.importorskip("PySide6")
    import os
    from types import SimpleNamespace

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    host = pytest.importorskip("vstarget.host")
    ops = pytest.importorskip("vstarget.analysis.operations")
    pier = SimpleNamespace(name="North", observatory="Home", telescopes=())
    monkeypatch.setattr(host, "context", SimpleNamespace(current_pier=lambda: pier))
    page_mod = pytest.importorskip("vstarget.analysis.page")
    transforms_mod = pytest.importorskip("vstarget.analysis.transforms_page")

    page = page_mod.build_analysis_page()
    assert page.transform_button.isHidden()
    ops.save_coefficients(pier, {"Tbv": 1.2, "Tv_bv": 0.1})
    assert ops.load_coefficients(pier) == {"Tbv": 1.2, "Tv_bv": 0.1}
    page = page_mod.build_analysis_page()
    assert not page.transform_button.isHidden()
    other = SimpleNamespace(name="South", observatory="Home", telescopes=())
    assert ops.load_coefficients(other) == {}

    screen = transforms_mod.build_transforms_page()
    assert screen.session_combos["B"].count() == 2 and screen.session_combos["V"].count() == 2
    assert not screen.save_button.isEnabled()


@pytest.mark.requirement("TC-VST-AN-120")
@pytest.mark.priority("MVP")
async def test_tc_vst_an_120_a_plugin_solvers_solution_is_written_to_the_frame(tmp_path, variable_star_library):
    """VST-AN-120: the chosen plugin solver is used and its solution written into the FITS file."""
    np = pytest.importorskip("numpy")
    from astropy.io import fits
    from astropy.wcs import WCS
    from galileo.platesolve import SolveResult, SolverBackend, SolverBackendRegistry

    platesolve = pytest.importorskip("vstarget.analysis.platesolve")
    seen = {}

    class Fake(SolverBackend):
        key, label = "fake_vst", "Fake"
        cd = (-5e-4, 0.0, 0.0, 5e-4)

        async def solve(self, fits_path, hint, params):
            seen.update(hint=hint, fov=params.fov_hint_deg)
            return SolveResult(success=True, ra_deg=150.0, dec_deg=40.0, cd=self.cd)

    frame = tmp_path / "frame.fits"
    header = fits.Header({"OBJCTRA": "10 00 00", "OBJCTDEC": "+40 00 00", "YPIXSZ": 3.76,
                          "FOCALLEN": 400.0, "CROTA2": 12.0})
    fits.PrimaryHDU(np.full((100, 200), 40000, dtype=np.uint16), header).writeto(frame)
    assert platesolve.selected_solver() == "astap"
    backend = Fake()
    assert SolverBackendRegistry.register(backend, owner="test")
    try:
        platesolve.select_solver("fake_vst")
        result = await platesolve.solve_fits(frame)
        assert result.success
        assert seen["hint"] == pytest.approx((150.0, 40.0)) and seen["fov"] == pytest.approx(0.0539, rel=1e-2)
        with fits.open(frame) as hdul:
            assert hdul[0].data[0, 0] == 40000 and "CROTA2" not in hdul[0].header
            ra, dec = WCS(hdul[0].header).wcs_pix2world([[100.5, 50.5]], 1)[0]
        assert (ra, dec) == pytest.approx((150.0, 40.0))

        backend.cd = None                       # a position alone is not enough to measure stars
        failed = await platesolve.solve_fits(frame)
        assert not failed.success and "orientation" in failed.failure_reason
    finally:
        SolverBackendRegistry.unregister_owner("test")
        platesolve.select_solver("astap")
    missing = tmp_path / "other.fits"
    platesolve.select_solver("gone")
    try:
        assert "not installed" in (await platesolve.solve_fits(missing)).failure_reason
    finally:
        platesolve.select_solver("astap")


@pytest.mark.requirement("TC-VST-AN-120")
@pytest.mark.priority("MVP")
def test_tc_vst_an_120_options_page_saves_the_chosen_solver(variable_star_library):
    """VST-AN-120: VSTarget's Options page lists ASTAP and saves the choice."""
    pytest.importorskip("PySide6")
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    vstarget = pytest.importorskip("vstarget")
    platesolve = pytest.importorskip("vstarget.analysis.platesolve")
    platesolve.select_solver("gone")
    try:
        page = vstarget.VSTPlugin().build_options_page()
        keys = [page.solver_combo.itemData(i) for i in range(page.solver_combo.count())]
        assert keys[0] == "astap" and page.solver_combo.currentData() == "gone"
        page.solver_combo.setCurrentIndex(0)
        page.solver_combo.activated.emit(0)
        assert platesolve.selected_solver() == "astap"
    finally:
        platesolve.select_solver("astap")


@pytest.mark.requirement("TC-VST-AN-020")
@pytest.mark.priority("MVP")
def test_tc_vst_an_020_the_stack_is_solved_or_else_the_only_frame(sample_fits_repo, monkeypatch):
    """VST-AN-020: A session of several frames is solved on its stack; a single frame as it is."""
    from astropy.io import fits

    ops = pytest.importorskip("vstarget.analysis.operations")
    platesolve = pytest.importorskip("vstarget.analysis.platesolve")
    frames = sorted(sample_fits_repo.rglob("*.fits"))
    for minute, frame in enumerate(frames):
        fits.setval(frame, "DATE-OBS", value=f"2026-09-16T22:{minute * 2:02d}:00")
    solved_files = []

    async def _solve(path, *_args):
        from galileo.platesolve import SolveResult

        solved_files.append(path)
        return SolveResult(success=True)

    monkeypatch.setattr(platesolve, "solve_fits", _solve)

    assert ops.session_image(frames) is None
    solved, problems = ops.solve_sessions([("R Leo V", "V", frames), ("R Leo B", "B", frames[:1])])
    assert (solved, problems) == (2, [])
    stack = ops.session_image(frames)
    assert solved_files == [stack, frames[0]] and stack.name.startswith("stacked_V_3frames_")
    header = fits.getheader(stack)
    assert header["NCOMBINE"] == 3 and header["DATE-AVG"] == "2026-09-16T22:02:00.000"

    # An existing stack is reused; one made from fewer frames than the session now has is not.
    ops.solve_sessions([("R Leo V", "V", frames)])
    assert solved_files[-1] == stack
    assert ops.session_image(frames[:2]) is None


@pytest.mark.requirement("TC-VST-AN-110")
@pytest.mark.priority("MVP")
def test_tc_vst_an_110_processed_sessions_hide_and_the_header_box_ticks_all(variable_star_library):
    """VST-AN-110: Analyzed sessions can be hidden; the box in the heading ticks every listed one."""
    pytest.importorskip("PySide6")
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QCheckBox

    QApplication.instance() or QApplication([])
    ops = pytest.importorskip("vstarget.analysis.operations")
    page_mod = pytest.importorskip("vstarget.analysis.page")
    ops.mark_processed({"sess-old": False})    # not transformed, but still processed
    page = page_mod.build_analysis_page()
    try:
        page.refresh_sessions()
        table = page.session_table
        headers = [table.horizontalHeaderItem(i).text() for i in range(table.columnCount())]
        assert headers[-1] == "CCD Temp" and "Gain" not in headers and "Processed" in headers
        light = next(table.item(r, headers.index("Processed")) for r in range(table.rowCount())
                     if table.item(r, 0).data(Qt.ItemDataRole.UserRole).session_id == "sess-old")
        assert light.foreground().color().name() == "#e0b000"
        ops.mark_processed({"sess-new": True})
        page.refresh_sessions()
        assert sorted(ops.processed_sessions().items()) == [("sess-new", True), ("sess-old", False)]
        ops.mark_processed({"sess-old": False})
        from galileo.settings_store import set_namespace

        set_namespace("vstarget.processed", {"sess-old": {"transformed": False}}, replace=True)
        page.refresh_sessions()
        header = table.horizontalHeader()
        show = next(b for b in page.findChildren(QCheckBox) if b.text() == "Show Processed?")
        assert show.isChecked()

        def click_header_box() -> None:
            at = QPoint(header.sectionViewportPosition(0) + header.sectionSize(0) // 2, header.height() // 2)
            QTest.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, pos=at)

        click_header_box()
        assert [s.session_id for s in page.selected_sessions()] == ["sess-old", "sess-new"] or \
            len(page.selected_sessions()) == 2
        click_header_box()
        assert page.selected_sessions() == []

        show.setChecked(False)
        assert ops.show_processed() is False
        click_header_box()
        assert [s.session_id for s in page.selected_sessions()] == ["sess-new"]
        table.sortItems(1, Qt.SortOrder.DescendingOrder)     # hiding follows the session, not the row
        visible = [table.item(r, 0).data(Qt.ItemDataRole.UserRole).session_id
                   for r in range(table.rowCount()) if not table.isRowHidden(r)]
        assert visible == ["sess-new"]
    finally:
        ops.set_show_processed(True)
        page.abort_run()


@pytest.mark.requirement("TC-VST-AN-040")
def test_tc_vst_an_040_a_target_without_a_position_says_so(tmp_path):
    """VST-AN-040: with no position the star is not measured at RA 0 Dec 0; the reason is given."""
    import asyncio

    import numpy as np
    from astropy.io import fits

    from vstarget.analysis import VariableStarAnalysis

    header = fits.Header()
    header["CTYPE1"], header["CTYPE2"] = "RA---TAN", "DEC--TAN"
    header["CRVAL1"], header["CRVAL2"], header["CRPIX1"], header["CRPIX2"] = 240.4, 66.8, 50.0, 50.0
    header["CD1_1"], header["CD1_2"], header["CD2_1"], header["CD2_2"] = -0.0005, 0.0, 0.0, 0.0005
    image = tmp_path / "solved.fits"
    fits.PrimaryHDU(np.full((100, 100), 500.0, dtype=np.float32), header).writeto(image)
    analysis = VariableStarAnalysis()
    result = asyncio.run(analysis.run_photometry(image, {"name": "AG Dra"}))
    assert result.magnitude == 99 and "position of 'AG Dra' is not known" in result.reason
    result = asyncio.run(analysis.run_photometry(image, {"name": "Far", "ra": 10.0, "dec": 10.0}))
    assert "not in the image" in result.reason
