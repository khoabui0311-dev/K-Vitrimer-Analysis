# CX-32: advanced TGA workspace candidate

Stacked on CX-31 (90d1576), after independent Claude review. The maximum-DTG tangent onset core is unchanged from CL-18B (427d459), blob 7b1ab0bae8ca94127654ba22b1ed037d7a67c575.

- Source token/schema v2 binds the complete uploaded bytes and declared settings. The old simple two/three-column format is still accepted. An explicit one-based mapping declares total column count, temperature, mass, and optionally gas, so leading time and other columns need not be stripped. Mapped columns must be distinct and in bounds; all rows must have the declared width. Trailing whitespace-only physical lines without a delimiter are ignored (but still in raw hash); interior blank/malformed rows are refused.
- Maximum-DTG tangent onset uses a baseline window and a disjoint DTG window, with explicit relative tie tolerance and either of the two labelled bounds policies from CL-18B. It is **not** the two-window extrapolation definition. Isothermal or gas-switch segments inside the analysis span are refused.
- Result JSON keeps the exact rational calculation. The UI displays the mass trace with separate baseline/fit/tangent/onset overlays and a separate unsmoothed DTG axis using the exact result projected to floats. No extrapolation beyond labelled segments, no smoothing, phase/mechanism assignment, kinetics or standards claims. Unrepresentable overlays are omitted with explicit warning rather than changing the exact result.
- Gates: CX-31 regression HTTP (10 successes, 12 refusals); advanced HTTP (3 successes, 14 refusals), including independent 55 °C intersection, −2 %/°C derivative, K/percent data, mapping and exact selected line evidence. TypeScript + Vite build. No authentic TGA file or new real-browser check in this turn; request independent browser/API review before combining with installer.
- Reuse strategy: use established scientific packages rather than cloning whole third-party applications; see issue #6 owner's steering. SciPy is already bundled. Additional packages must pass pinned-version, license/notice, dependency/Windows installation and independent scientific acceptance gates.

## CX-57: owner-approved default for new analyses

- Two-window onset: highest baseline-window temperature < onset <= highest loss-window temperature.
- Maximum-DTG onset: highest baseline-window temperature < onset < DTG peak temperature.
- The preview advertises both policy IDs and labels, preselecting the conservative policy for new analyses, method switches and source reloads. Legacy bounds remain explicit opt-in; a refused conservative analysis never falls back automatically.
- Both HTTP onset requests still require an explicit policy. Older omitted-policy two-window core calls retain legacy behavior; calculation formulas, definition IDs and historical exact results are unchanged. Downloaded result JSON records the selected policy. TGA remains stateless.
