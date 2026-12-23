"""Desktop kinetics starts without unresolved two-mode fits, and says so (R3)."""
import numpy as np
import pandas as pd
from streamlit.testing.v1 import AppTest

from tests import APP_PATH


def test_unresolved_dual_fits_start_excluded(monkeypatch):
    from can_relax.gui.tabs import tab_pub_main
    from can_relax.io import parser
    monkeypatch.setattr(tab_pub_main, 'save_and_download', lambda *args: None)
    t = np.geomspace(1., 5000., 120)

    def records(path):
        return [{'Temp': temp, 'Curve_ID': f'curve_{i}', 'Data': pd.DataFrame({
            'Time': t, 'Modulus': 2*np.exp(-(t/tau)**.6)})}
            for i, (temp, tau) in enumerate([(110, 900.), (130, 600.), (150, 300.)])]
    monkeypatch.setattr(parser, 'parse_curve_records', records)
    app = AppTest.from_file(APP_PATH, default_timeout=90).run()
    app.checkbox(key='use_example_data').check().run()
    app.selectbox(key='analysis_fit_model').select('Dual_KWW').run()
    next(b for b in app.button if 'Run Analysis' in b.label).click().run()
    assert not app.exception
    results = app.session_state['results']
    assert len(results) == 3
    assert all('modes_unresolved' in r['Fits']['Dual_KWW']['flag_codes'] for r in results)
    frame = app.session_state['kinetics_df']
    assert len(frame) == 3 and not frame['Include'].any()
    assert any('left out by default' in w.value for w in app.warning)
