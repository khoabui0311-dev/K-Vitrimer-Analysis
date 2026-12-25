"""Send to Figure Studio: the studio sends the drawn figure of the current ticks, once, with exactly its curves."""
import shutil
import subprocess
from pathlib import Path

import pytest

from vitrifit_dma import figure_transfer
from vitrifit_dma.workspace import Workspace

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "vitrifit_dma/static/figure_send.js"
TEST = ROOT / "tests/js/studio_figure_send.test.mjs"
node = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")


def run(module):
    return subprocess.run(["node", str(TEST), str(module)], capture_output=True, text=True, timeout=60)


@node
def test_only_the_current_figure_is_sent_once():
    done = run(MODULE)
    assert done.returncode == 0, done.stderr


@node
@pytest.mark.parametrize("line,broken", [
    ("drawn && drawn.run === wanted ? drawn : null", "drawn"),
    ("      if (run !== wanted) return false;\n", ""),
    ("if (figure() !== wantedFigure || holds !== at) throw", "if (false) throw"),
    ("|| holds !== at", ""),
    ("!!figure() && !held &&", "!!figure() &&"),
    ("if (open) held -= 1", "held -= 1"),
    ("      if (!this.canExport) throw", "      if (false) throw"),
    ("if (problem) throw", "if (false) throw"),
    ("return !sending && this", "return this"),
    ("&& !blocked(figure())", ""),
    ("sending = false; }", "}"),
    ("samples.filter(id => included.includes(id))", "samples"),
    ("...(ticks ? ['ticks'] : [])", ""),
    ("(reset || ", "("),
    ("all.filter(s => s.included)", "all"),
])
def test_each_guard_is_needed(tmp_path, line, broken):
    source = MODULE.read_text(encoding="utf-8")
    assert source.count(line) == 1
    copy = tmp_path / "figure_send.mjs"
    copy.write_text(source.replace(line, broken), encoding="utf-8")
    assert run(copy).returncode != 0


@pytest.mark.parametrize("template", ["F1", "F2", "F3", "F4", "T1", "T2"])
def test_replies_name_the_requested_specimens(template):
    """The ids that the studio compares are in every reply, for each figure that uses the ticks."""
    ws = Workspace()
    ws.load_demo()
    target = ws.tensile if template[0] == "T" else ws
    for averaging in (False, True):
        target.averaging = averaging
        ticked = [target.order[0], *target.order[2:]]
        target.set_figure_format({"template": template}, ticked)
        samples, groups = target.figure_inputs()
        for panel in figure_transfer.build(samples, target.figure_format, groups, ws.name)["panels"]:
            pins = [t["pin"] for t in panel["traces"]]
            ids = [m["specimen"] for p in pins for m in (p["members"] + p["skipped"] if "members" in p else [p])]
            ids = list(dict.fromkeys(ids))
            if template in ("F1", "F3"):
                assert ids == ticked[:1]
            elif template in ("F2", "T1"):
                assert ids == ticked
            else:
                assert ids and set(ids) <= set(ticked)
