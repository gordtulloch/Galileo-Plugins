# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Qt panel widgets for the VSTarget plugin's two science sub-panels."""

from __future__ import annotations


def build_vst_page() -> object:
    """Return the Variable Star Planning panel widget.

    The panel itself lives in :mod:`vstarget.planning.page`; this stays the
    entry point ``VSTPlugin.build_page()`` calls, and imports lazily so the
    module is importable without Qt present.
    """
    from vstarget.planning.page import VSTPlanningPage
    return VSTPlanningPage()


def build_vst_analysis_page() -> object:
    """Return the Variable Star Analysis panel widget (:mod:`vstarget.analysis.page`)."""
    from vstarget.analysis.page import build_analysis_page
    return build_analysis_page()
