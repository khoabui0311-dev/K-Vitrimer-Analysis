# CX-38: explicit Maxwell-equivalent threshold calculator

Open **Advanced Relaxation**, then **Maxwell-equivalent Tv · manual
calculator**. This standalone, stateless calculation uses user-declared
characteristic times and modulus per temperature; it does not read or
verify saved fits, change their kinetic prediction panels, or persist data.

Enter 3–64 distinct Celsius temperatures, characteristic time in seconds and
modulus (one row per temperature, dot decimal). Declare Pa or MPa, shear or
tensile, loading-origin amplitude or storage-modulus proxy, conversion or
none, extrapolation consent, and the threshold. Tg is optional. Explicitly
confirm all points are single Maxwell characteristic times with a zero
equilibrium plateau. One may repeat a constant modulus manually as an
assumption. Replicates must be averaged explicitly before entry.

The reference core is CL-22B (blob d19a929793152c24ef5bacf977d8177b30c1e60f)
with CL-19C (blob 8fc67b65fdf94eb538c15ccd1dd93306bf27f994), imported verbatim
from CL-34 exact 28b62a9e4b6b7835c6ab9ec0a013e7582e2e8e36. It fits ln(Gτ)
or labelled tensile Eτ versus 1/T (K), returns the threshold temperature,
apparent Ea, R², measured input window and warning flags. The threshold
is an operational model result, not a measured transition. A below-Tg
root and extrapolation are labelled. E/3 is applied only for explicit
tensile conversion. The storage modulus proxy is not loading-origin G(0).
The integral formula for stretched/multimode models is not invoked by this
calculator; the CL-19 core is staged for separate integration.

POST /api/tv/maxwell-equivalent requires every field including nullable
tensile_to_shear and glass_transition_c. Inputs and exact core provenance
are returned and downloadable as JSON. No standard conformity, fit
verification, confidence interval or zero-shear claim for the proxy.

Synthetic gate: `PYTHONPATH=. python tests/test_v2_tv_workspace.py` (or
pytest). It checks exact Arrhenius root/Ea for varying modulus, explicit
E/3 versus tensile-type result, integral identity for a single Maxwell mode,
24 refusals and 100 independent NumPy regressions. Web build and browser
cross-review are separate gates.
