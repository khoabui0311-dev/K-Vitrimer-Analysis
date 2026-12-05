"""CL-69: synthetic library with fitted relaxation runs, two saved figures and one style preset."""
from validation.cl68_seed import seed as relaxation_seed

KIN = {"plot_type": "kinetics", "kinetic_model": "Arrhenius", "temperature_c": 0, "windows": {},
       "arrhenius_policy": "equal_temperature_mean_ln_tau_v1"}


def seed(c):
    ids = relaxation_seed(c, fit=False)
    other_curves = c.get(f"/api/experiments/{ids['other_experiment']}/curves").json()
    fit = lambda cv: c.post(f"/api/curves/{cv['id']}/fit", json={"model": "Single_KWW", "plateau": "Zero"}).json()["run_id"]
    a_runs = [fit(cv) for cv in ids["curves"]]
    b_runs = [fit(cv) for cv in other_curves]
    curves_fig = c.post("/api/figures", json={"name": "A-1 relaxation curves", "run_ids": a_runs,
                        "composition": {"plot_type": "curves"}, "overrides": {"pub_xscale": "Log"}}).json()["id"]
    kin_fig = c.post("/api/figures", json={"name": "A-1 Arrhenius", "run_ids": a_runs, "composition": KIN, "overrides": {}}).json()["id"]
    preset = c.post("/api/figures/presets", json={"name": "Thesis style", "settings": {"pub_relfont_family": "Times New Roman"}}).json()["id"]
    return {**ids, "a_runs": a_runs, "b_runs": b_runs, "curves_figure": curves_fig, "kinetics_figure": kin_fig, "preset": preset}
