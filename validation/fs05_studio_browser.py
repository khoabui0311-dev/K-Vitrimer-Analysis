"""FS-05 browser checks of Figure Studio. Synthetic, isolated library.

    OUT=shots python validation/fs05_studio_browser.py              # all parts
    OUT=shots python validation/fs05_studio_browser.py calculated   # one part
"""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validation import fs02_figure_stability_browser as fs02  # noqa: E402
from validation.fs05_backlog_browser import seed_fits  # noqa: E402


def studio(u):
    u.p.goto(u.base)
    u.b("Figure Studio").first.click()
    u.b("Multi-panel Studio").click()
    u.p.get_by_label("Figure project name").wait_for()


def calculated(u, fixture):
    """A calculated figure shows the same warnings before saving, after export and in the file response."""
    studio(u)
    panels = u.p.locator(".composer-panel")
    panels.first.get_by_role("button", name="Remove").click()
    rows = panels.first.locator(".composer-source label")
    for i in range(rows.count()):
        if "Material A" in rows.nth(i).inner_text():
            rows.nth(i).locator("input").check()
    panels.first.get_by_label("Set window (°C)").check()
    u.f("Material A minimum temperature").fill("110")
    u.b("Preview composition").click()
    u.p.get_by_alt_text("Rendered multi-panel figure preview").wait_for()
    shown = u.p.locator(".saved-figure-preview [role=status]").all_inner_texts()
    assert any("Excluded from the fit: 100" in n for n in shown), shown
    u.p.get_by_label("Figure project name").fill("Windowed fit")
    u.saving(u.b("Save new figure project"))
    u.p.get_by_label("Export format").select_option("svg")
    with u.p.expect_download(), u.p.expect_response(lambda r: "/export?fmt=svg" in r.url) as reply:
        u.b("Export saved figure").click()
    assert reply.value.headers.get("x-vitrifit-notices")
    u.p.locator("section").filter(has_text="Saved publication project").locator("p[role=status]").filter(has_text="Excluded from the fit").wait_for()
    u.p.screenshot(path=fs02.OUT / "calculated-warnings.png", full_page=True)
    print("Calculated figure: warnings shown in the preview, sent with the export and shown again after it", flush=True)


PARTS = {"calculated": (calculated, 5173)}
fs02.seed = seed_fits
for part, (work, port) in PARTS.items():
    setattr(fs02, part, work)
    fs02.PORTS[part] = port

if __name__ == "__main__":
    if len(sys.argv) > 1:
        fs02.run(sys.argv[1])
    else:
        sys.exit(max(subprocess.call([sys.executable, __file__, part]) for part in PARTS))
