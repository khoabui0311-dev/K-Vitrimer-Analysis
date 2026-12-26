"""Figure Studio shows the settings of the selected part only (FS-06).

`select_part` chooses the part that has a field, in the part list, as a person does. It asserts nothing.
"""
import re

CURVE = ("Curve color", "Curve label", "Line style", "Line width", "Marker style", "Marker size", "Marker fill", "Marker spacing", "Curve offset", "Curve plot type",
         "Curve Y axis", "Error bar ends", "Bar fill", "Bar pattern", "Outline width")
LEGEND = ("Legends", "Legend position", "Legend left", "Legend top", "Legend columns")
PANEL = ("Panel title", "Group display", "Bars show", "Error of the mean", "Bins by", "Show an inset", "Several series", "Height", "Number of bins", "Bin width", "Bin edges")
ORDER = ("Move earlier", "Move later", "Duplicate panel", "Remove panel")
PAGE = ("Journal size", "Width (mm)", "Height (mm)", "Width (pt)", "Height (pt)", "Size unit", "Columns", "Style preset", "Page margin", "Gap between columns", "Gap between rows",
        "Axis line", "Panel letters", "Letter size", "Plot area width", "Plot area height", "Tick direction", "Tick length", "Minor ticks", "Font", "Preset name")
SIDES = ("X", "Left Y", "Right Y", "Third Y")


def parts(page):
    return page.get_by_role("navigation", name="Figure parts")


def choose(page, name):
    """Select one row of the part list, unless it is the selected one."""
    button = parts(page).get_by_role("button", name=name, exact=True)
    if button.get_attribute("aria-pressed") != "true":
        button.click()


def select_part(page, field):
    if not parts(page).count() or not parts(page).is_visible():
        return
    side = next((s for s in SIDES if field.startswith(s + " ")), None)
    if field in PAGE:
        choose(page, "Page and style")
    elif field in LEGEND:
        choose(page, "Edit legend")
    elif field in PANEL + ORDER:
        tab = parts(page).locator(".fs-tabs > div.active > button")
        if tab.get_attribute("aria-current") != "true":
            tab.click()
    elif side:
        choose(page, f"Edit {side} axis")
    elif field in CURVE and not any(b.get_attribute("aria-pressed") == "true" for b in parts(page).get_by_role("button", name=re.compile("^Edit curve ")).all()):
        choose(page, "Edit curve 1")


def unfold(page, title):
    """Open a folded group of settings, unless it is open."""
    summary = page.locator("summary", has_text=title).filter(visible=True).first
    if not summary.evaluate("e=>e.parentElement.open"):
        summary.click()
