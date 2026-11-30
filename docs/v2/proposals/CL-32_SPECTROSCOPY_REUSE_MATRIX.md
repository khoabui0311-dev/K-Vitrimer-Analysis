# CL-32: reuse and packaging feasibility matrix for FTIR, XRD and NMR

Status: proposal (docs only). Requested in issue #6 by owner steering comment 7277165446 (2026-11-30). Claim 7277978906.
Base `7db445fd5bce5e1cdcd96e12d3a920a156c68919`. This file adds no dependency and no code. It changes nothing in the installer, the requirements or the CI.

Evidence labels: **[V]** executed here; **[R]** read from the upstream git tree at the exact commit; **[U]** unverified.
Method [V]: on 2026-11-30 I ran `git ls-remote` and a shallow clone of each upstream at its latest release tag. From that tree I read `LICENSE*`, `pyproject.toml`/`setup.py` and the file list. PyPI could not be reached from this environment, so the wheel tags on PyPI were not inspected. Statements about wheels come from the source tree (pure Python or compiled) and are marked [U] where they matter.

This is not legal advice. The license column classifies the text. Khoa decides on compatibility with the repository's custom "Academic and Research License".

## 1. Matrix

| Upstream | Release / exact commit | License (blob) | Runtime deps | Build / Windows | Network at runtime | Role for VitriFit |
|---|---|---|---|---|---|---|
| scipy/scipy | **v1.17.1** `527eb7fd7953a1de068f94bf8b322f249b9405ae` (already pinned in `requirements-desktop-lock.txt`); latest v1.18.1 `e4e854eaa8f18d807cd3496028e257e36caa93cc` | BSD-3-Clause (`LICENSE.txt` `1032aec`) [R] | numpy (already bundled) | compiled. Already in the desktop lock and CI. **1.18.x needs Python >=3.12** [R], but CI still runs 3.11, so keep 1.17.1 (`>=3.11`) [R] | none | **Use now.** `signal.find_peaks`, `peak_prominences`, `peak_widths` for observed peaks and widths. `optimize.least_squares`/`curve_fit` only for an explicitly requested profile fit. |
| derb12/pybaselines | v1.2.1 `6f8d927e08577a9c5af5f34129b14d57c12725f6` | BSD-3-Clause (`LICENSE.txt` `948456f`; pyproject `license = "BSD-3-Clause"`) [R] | numpy>=1.20, scipy>=1.6 [R] | hatchling, no C/Cython/Fortran sources in the tree [R], so it should ship as a `py3-none-any` wheel [U] | none expected [U, import graph not audited] | **Candidate (first new dependency).** User-selected baseline algorithms (for example `modpoly`, `asls`, `arpls`, `snip`) with every parameter explicit and recorded. |
| jjhelmus/nmrglue | v0.12 `f4a2c1f3cbb499e6b9d91d38cb5355776fe0b047` (master is ahead at `cd0c2c9d…`) | BSD-3-style, 3 clauses (`LICENSE.txt` `b8f465b`) [R] | numpy, scipy (`setup.py`) [R] | setuptools, no `.c`/`.pyx` files [R], so pure Python [U for wheel] | none expected [U] | **Candidate, NMR import only.** Bruker/Varian/Pipe readers. Processing (apodization, FT, phase) only with explicit parameters. Never auto-phase. |
| nzhagen/jcamp | **no release tags**; master `9a4af7d3f0cf6aa8d27913426334dec1f5b06130` (2026-07-15, pyproject version 1.3.2) | MIT (`LICENSE.txt` `382503a`) [R] | numpy only [R] | flit_core, pure Python [R] | none expected [U] | **Candidate, JCAMP-DX import (FTIR/NMR).** Pin by version and commit. Whether PyPI 1.3.2 equals this commit is [U]. The parser is small, so vendoring with attribution is an alternative. |
| lmfit/lmfit-py | 1.3.4 `0566445d224889e882cea9d0e404324c3fe265e3` | BSD-3-Clause (`LICENSE` `136006a`) [R] | asteval>=1.0 (MIT, 1.0.10 `e0f7945`), uncertainties>=3.2.2 (BSD-3-style, 3.2.4 `3045fe4`), dill>=0.3.4 (BSD-3-style, 0.4.1 `a9d4d39`), numpy>=1.24, scipy>=1.10 [R] | all pure Python [U] | none | **Defer.** It is a wrapper over scipy that adds three dependencies. `asteval` evaluates constraint *strings*, so user input would need sandboxing. Bounded parameters are internally transformed, which changes how uncertainties are reported. scipy `least_squares` covers what CL-31 needs. |
| spectrochempy/spectrochempy | 0.8.4 `a24783d15c3c6d81007585dabd705fa23e3f22e5` | CeCILL-B (`LICENSE` `d661634`), a BSD-like license under French law with a citation/attribution obligation [R] | 17 deps including ipython, matplotlib, scikit-learn, osqp, numpy-quaternion, pint, **requests** [R] | heavy dependency tree | `requests` is a runtime dependency [R]. Offline use is unproven [U] | **Reference only.** Too heavy to bundle, and the license needs review. Use it to cross-check algorithms, not as a dependency. |
| AdvancedPhotonSource/GSAS-II | v5.11.0 `1dd43114ed88ef7dff264e44a8cb7fa51bffb6ce` | custom Argonne open-source license with a redistribution **acknowledgment clause**, plus a U.S.-Government-work notice for `NIST_profile` (`LICENSE` `7ea029d`) [R] | numpy, scipy, pycifrw [R] | meson-python with 63 Fortran/C source files [R], so a Windows compiled build is a burden | not assessed | **Defer (full integration out of scope).** Use only as an external reference oracle for diffraction profiles. |

FTIR and XRD 1-D peaks need scipy, plus pybaselines if baselines go beyond the existing explicit polynomial or linear choice. NMR adds nmrglue for vendor formats. JCAMP-DX adds jcamp. Of these, only scipy is already bundled.

## 2. Recommendation (for the owner's decision)

1. **CL-31 XRD core: scipy only, no new dependency.** VitriFit owns the explicit 2θ unit (degrees), the axis order as recorded, user-selected windows, the baseline choice (linear between explicit endpoints, as in the thermal cores), the signed area (`numpy.trapezoid` or an exact trapezoid over source points), validation, provenance and plotting. scipy provides `find_peaks`/`peak_widths` inside the window with explicit `prominence`/`rel_height`, never defaults that the user cannot see. There is no phase assignment, crystallinity or Scherrer output.
2. **Next dependency to gate: pybaselines v1.2.1.** It has a permissive license, is pure Python and depends only on numpy and scipy. Add it only after the separate CI, size and smoke gate the owner asked for.
3. **Import-only adapters later:** jcamp (MIT) and nmrglue (BSD-3) each sit behind a VitriFit reader that keeps the raw bytes and SHA-256 and converts units explicitly.
4. **Do not bundle:** lmfit (no added value over scipy for now, and it adds an expression evaluator), spectrochempy (heavy, CeCILL-B, `requests`) or GSAS-II (compiled Fortran, custom license).

## 3. Adaptation plan (applies to any adopted library)

- **Wrapper boundary.** There is one VitriFit module per technique, and only that module imports the upstream library. The public result is a VitriFit dataclass. No upstream object crosses the API.
- **Provenance.** Each result records `library`, `version`, the exact upstream commit (from this table), the function name and **every parameter passed**, including the values VitriFit chose explicitly. VitriFit never relies on an upstream default silently. Any parameter that the upstream function would otherwise default is passed explicitly.
- **Refusals stay in VitriFit.** This covers missing units, a non-monotonic axis when the method requires one, NaN, windows outside the data, and ambiguous peaks (ties are reported, not resolved silently).
- **Offline.** Add an import-time test with the network disabled (socket patched to raise) that imports the wrapper and runs one synthetic analysis.
- **Attribution.** Add a `THIRD_PARTY_NOTICES` entry with the license text for each bundled library. No third-party GUI code is copied, and no raw lab data is used.
- **Version pin.** Pin each library in `requirements-desktop-lock.txt` only within the separate installer gate, not in feature branches.

## 4. Synthetic test plan (per lane, no lab data)

- **XRD (scipy).** Two Gaussian peaks at known 2θ (for example 20.0° and 25.0°, σ = 0.1°) on a linear baseline, with an exact area per peak. Checks: the observed peak index equals the analytic maximum on the grid; `peak_widths` at `rel_height=0.5` matches 2.3548σ within the grid spacing; the trapezoid area after baseline subtraction matches the analytic area to a stated tolerance; reversing the axis gives the same peaks after the explicit reorder; a plateau tie is refused or reported.
- **FTIR baseline (pybaselines).** A known polynomial baseline plus a Lorentzian band. `modpoly` with an explicit order recovers the baseline to a stated RMS, and the result records every parameter. Wavenumber descending order is preserved as recorded.
- **NMR import (nmrglue).** Write a synthetic NMRPipe file with nmrglue's own writer, then read it back. Check the byte SHA, the dimension and the spectral-width metadata. Test no processing defaults.
- **JCAMP-DX (jcamp).** Use a hand-written minimal `##XYDATA=(X++(Y..Y))` file, including XFACTOR/YFACTOR scaling and a descending X. Compare against an independent hand decode.

## 5. Not done / open points

- PyPI wheel tags (win_amd64 or none-any) and wheel sizes were not inspected because PyPI was not reachable here [U]. The installer gate must confirm them on a Windows runner with Python 3.13.
- The import graphs of pybaselines, nmrglue and jcamp were not audited for network or plotting imports [U].
- Licenses were checked only for the packages listed. Transitive dependencies beyond lmfit's direct ones were not.
- The license-compatibility decision against the repository license is the owner's.
