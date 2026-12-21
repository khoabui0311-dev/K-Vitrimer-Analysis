# VitriFit 2 integration candidate

This is a **development integration branch only**, not a release or a
replacement for the shipped Streamlit product. Original PRs remain open.

Frozen inputs:

| Component | Exact Git commit |
| --- | --- |
| Released Streamlit reference (main) | c2d4078f30dbaa839579a25e6c54b897390415c6 |
| Fit reliability (PR #5) | 1b1ed6fbf4d99a1eaeadd8da1dd69d282fba888f |
| React/FastAPI foundation (PR #1) | f2ae8783e384714d6c8ef4f116f1b077305240a5 |
| Shared kinetic eligibility (PR #7) | d49633e2bef4600267d4f8ad21f06b8e6415959f |
| Arrhenius replicate policy (PR #8) | de85878eab6b80914321982e83b2738812a8d90c |

Start from main, fast-forward to PR #5, and merge PR #8, which includes
the foundation and PR #7. The merge keeps both histories. Resolution:

- Analyzer: union the reliability flags/optimizer/residual diagnostics and
  structured tau-window reason code. Only the tau-window code is an
  exclusion criterion; reliability screening flags are not.
- Streamlit Publication: keep existing .vstyle controls, export formats
  and release renderer; also retain the optional v2 SQLite preset bridge.
  Neither style store overwrites the other. V2 figure styles remain separate.
- Five overlapping test files have identical test functions on both inputs.
  Keep the reference branch's shared absolute APP_PATH and robust point
  editor capture. No test function from either head is removed.
- Adopt the foundation import bugfix (explicit field names before °C
  context suffix; genuine BIFF XLS support) on this candidate only.
  The source XLS reader is pinned in the reference installer lock and
  included in the candidate build. No released installer is changed.
- Retain release version 2.0.0-rc.3.dev.1 for the Streamlit reference;
  React/FastAPI stays an independent development workspace.
- Project checks run all tests with the v2 dependencies. The Windows
  reference installer workflow runs the legacy tests in its locked
  environment, not v2 API tests; the cross-platform matrix gates both.

Scientific policies: preserve first-retained reference, actual elapsed
time, v2 explicit masks, v1 auto-trimming as reference, minimum eligibility,
model definitions, modulus-based empirical Van't Hoff, exact-temperature
mean ln(tau) policy and historical-policy provenance. No old raw blobs or
saved results are rewritten. New fits can use PR #5's two-Maxwell multistart;
fitted uncertainty is not changed into a physical-identifiability guarantee.

Next milestones after integration CI and independent review:
1. Persist and expose fit engine/optimizer/covariance provenance in v2.
2. Read-only .vfit to v2 project import, .vstyle to preset migration.
3. Expose existing TTS and relaxation spectrum kernels in v2.
4. Schema migration, backup/restore and Windows v2 packaging.

No main merge or release until the user specifically approves.
