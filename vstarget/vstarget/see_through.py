# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Gord Tulloch

"""Lets Galileo's background picture show through the plugin's screens."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import QWidget


class _RestyleOnShow(QObject):
    def eventFilter(self, page, event) -> bool:
        if event.type() == QEvent.Type.Show:
            # Parts of a page styled while it was still being built keep a solid background once it is placed
            # in the window, so style the whole page again now that it is there.
            for widget in (page, *page.findChildren(QWidget)):
                widget.style().unpolish(widget)
                widget.style().polish(widget)
            page.removeEventFilter(self)
        return False


def see_through(page: QWidget) -> None:
    """Call once on a screen: its tables, headings and text boxes then show the background, as Galileo's own do."""
    page.setProperty("pictureViews", True)          # Galileo's theme rule for see-through tables and text boxes
    page.installEventFilter(_RestyleOnShow(page))
