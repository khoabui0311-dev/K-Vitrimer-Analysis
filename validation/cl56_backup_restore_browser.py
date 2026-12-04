"""CL-56 browser check: Backup & Restore UI restores only into a new folder after verification and confirmation.

Synthetic data in a temporary library. Requires a built UI (vitrifit2/web/dist).
Set CHROMIUM_EXECUTABLE if Chromium is not on the default Playwright path.
Set CL56_SCREENSHOTS to a directory to save the panel at 1366x768.
"""
import hashlib
import io
import math
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8000"


def seed(data_dir):
    os.environ["VITRIFIT2_DATA_DIR"] = str(data_dir)
    sys.path.insert(0, str(ROOT))
    from fastapi.testclient import TestClient
    from vitrifit2.api import app
    c = TestClient(app)
    pid = c.post("/api/projects", json={"name": "CL-56 QA"}).json()["id"]
    sid = c.post(f"/api/projects/{pid}/samples", json={"name": "Batch A"}).json()["id"]
    rows = "\n".join(f"{t},{2 * math.exp(-t / 300)}" for t in (1, 3, 10, 30, 100, 300, 1000))
    assert c.post(f"/api/samples/{sid}/experiments",
                  files={"file": ("r.csv", f"150,\nTime (s),Modulus (MPa)\n{rows}\n".encode(), "text/csv")}).status_code < 300
    return c.get("/api/backup").content


def damaged(payload):
    src, out = ZipFile(io.BytesIO(payload)), io.BytesIO()
    with ZipFile(out, "w", ZIP_DEFLATED) as dst:
        for name in src.namelist():
            if not name.startswith("raw_blobs/"):
                dst.writestr(name, src.read(name))
    return out.getvalue()


def fingerprint(root):
    return sorted((p.relative_to(root).as_posix(), hashlib.sha256(p.read_bytes()).hexdigest())
                  for p in root.rglob("*") if p.is_file())


def main():
    from playwright.sync_api import expect, sync_playwright
    shots = Path(os.environ["CL56_SCREENSHOTS"]) if os.environ.get("CL56_SCREENSHOTS") else None
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        ws = tmp / "ws"
        payload = seed(ws)
        good, bad = tmp / "good.zip", tmp / "damaged.zip"
        good.write_bytes(payload)
        bad.write_bytes(damaged(payload))
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("127.0.0.1", 8000))
        proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "vitrifit2.api:app", "--host", "127.0.0.1", "--port", "8000"],
                                cwd=ROOT, env={**os.environ, "VITRIFIT2_DATA_DIR": str(ws)},
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(120):
                try:
                    urlopen(BASE, timeout=1).close(); break
                except OSError:
                    time.sleep(.25)
            with sync_playwright() as p:
                opts = {"args": ["--no-sandbox"]}
                if os.environ.get("CHROMIUM_EXECUTABLE"):
                    opts["executable_path"] = os.environ["CHROMIUM_EXECUTABLE"]
                browser = p.chromium.launch(**opts)
                page = browser.new_page(viewport={"width": 1366, "height": 768})
                page.goto(BASE)
                page.get_by_role("button", name="Research Workspace", exact=True).click()
                panel = page.locator("section", has=page.get_by_role("heading", name="Restore a backup into a new library"))
                expect(panel).to_be_visible()
                zip_input = panel.get_by_label("Backup ZIP to restore")
                verify = panel.get_by_role("button", name="Verify backup")
                dest = panel.get_by_label("Destination folder")
                confirm = panel.get_by_role("checkbox")
                restore = panel.get_by_role("button", name="Restore into new library")

                # Nothing can be restored before a successful verification.
                expect(dest).to_be_disabled(); expect(confirm).to_be_disabled(); expect(restore).to_be_disabled()

                # A damaged archive: clear error, still nothing enabled.
                zip_input.set_input_files(str(bad)); verify.click()
                expect(panel.get_by_role("alert")).to_contain_text("Verification failed: this archive cannot be restored")
                expect(dest).to_be_disabled(); expect(restore).to_be_disabled()

                # A complete archive: verification report shown.
                zip_input.set_input_files(str(good)); verify.click()
                expect(panel.locator("#restore-verified")).to_contain_text("database integrity ok")
                expect(panel.locator("#restore-verified")).to_contain_text("Nothing has been restored yet")
                expect(panel.get_by_role("alert")).to_have_count(0)

                # Relative paths are rejected in the form.
                dest.fill("restored-library")
                expect(panel.get_by_text("Enter a full folder path", exact=False)).to_be_visible()
                expect(confirm).to_be_disabled(); expect(restore).to_be_disabled()

                # The active library is refused by the server and left byte-identical.
                before = fingerprint(ws)
                dest.fill(str(ws))
                expect(restore).to_be_disabled()           # explicit confirmation required
                confirm.check(); expect(restore).to_be_enabled()
                restore.click()
                expect(panel.get_by_role("alert")).to_contain_text("active library or is not empty")
                assert fingerprint(ws) == before, "active library changed"

                # Changing the destination clears the confirmation.
                target = tmp / "restored"
                dest.fill(str(target))
                expect(confirm).not_to_be_checked(); expect(restore).to_be_disabled()
                expect(panel.get_by_role("alert")).to_have_count(0)      # the earlier refusal no longer applies
                expect(panel).to_contain_text(f"new library will be created at {target}")
                if shots:
                    shots.mkdir(parents=True, exist_ok=True)
                    confirm.check()
                    panel.scroll_into_view_if_needed()
                    page.screenshot(path=str(shots / "restore-confirm-1366x768.png"))
                else:
                    confirm.check()
                restore.click()
                done = panel.locator("#restore-done")
                expect(done).to_contain_text("Restored and verified")
                expect(done).to_contain_text(str(target))
                expect(done).to_contain_text(f'--data-dir "{target}"')
                expect(done).to_contain_text("VITRIFIT2_DATA_DIR")
                expect(confirm).not_to_be_checked()
                if shots:
                    done.scroll_into_view_if_needed()
                    page.screenshot(path=str(shots / "restore-done-1366x768.png"))
                browser.close()
            archive = ZipFile(io.BytesIO(payload))
            assert (target / "vitrifit.sqlite3").read_bytes() == archive.read("vitrifit.sqlite3")
            blobs = [n for n in archive.namelist() if n.startswith("raw_blobs/")]
            assert blobs and all((target / n).read_bytes() == archive.read(n) for n in blobs)
            assert fingerprint(ws) == before, "active library changed"
        finally:
            proc.terminate(); proc.wait(10)
    print("PASS CL-56 browser: restore gated on verification and confirmation, damaged archive and active library "
          "refused with clear messages (active library unchanged), byte-identical restore, reopen guidance shown")


if __name__ == "__main__":
    main()
