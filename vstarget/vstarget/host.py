# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""The Pier and site Galileo has selected (core ``PLUG-160``, ``PLUG-230``).

The plugin keeps no telescope or location of its own: both are read from Galileo each time.
"""

from __future__ import annotations

#: The ``PluginContext`` given to ``VSTPlugin.activate``; ``None`` outside Galileo.
context = None


#: Opens the Live Photometry pane; set by the analysis plugin when it is activated.
show_live_photometry = None


def current_pier():
    """The selected Pier's ``PierInfo``, or ``None``."""
    getter = getattr(context, "current_pier", None)
    return getter() if getter else None


def site_location():
    """The selected Observatory's ``ObservingLocation``, or ``None``."""
    getter = getattr(context, "site_location", None)
    return getter() if getter else None


def telescope_names() -> list[str]:
    """The selected Pier's optical tube names, or its own name when it has none."""
    pier = current_pier()
    if pier is None:
        return []
    return [t.name for t in pier.telescopes] or [pier.name]


def describe() -> str:
    """The status-bar text for the selected Pier."""
    pier = current_pier()
    if pier is None:
        return "No Pier selected"
    tubes = ", ".join(t.name for t in pier.telescopes) or "none set in Equipment > Optics"
    return f"Pier: {pier.name}  |  Telescope: {tubes}"
