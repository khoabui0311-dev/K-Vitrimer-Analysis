"""Keep pandas duplicate grouping specific to the legacy automatic trim."""
import pandas as pd

from can_relax.vendor import kpa_rel_fit


class DataProcessor(kpa_rel_fit.DataProcessor):
    @staticmethod
    def group_duplicate_times(t, g):
        grouped = pd.DataFrame({'t': t, 'g': g}).groupby('t', sort=True).mean()
        return grouped.index.to_numpy(), grouped['g'].to_numpy()
