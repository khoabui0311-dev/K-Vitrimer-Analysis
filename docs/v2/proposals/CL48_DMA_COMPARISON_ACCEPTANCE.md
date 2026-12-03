# CL-48 — DMA comparison acceptance (prepares the comparison slice after CX-66)

Test and documentation only. Base: accepted CX-65 `fc372d3`. The tests give the same result on the CX-66 head `d0bb1b5`. Synthetic data only. **No schema change:** every input comes from records that today's code already stores. These are:
- the measurement's `conditions_json`;
- the guided analysis config, window and physical rows;
- the specimen and sample (batch) links, read through `load_material_source`.

- **Tests:** `tests/test_cl48_dma_comparison_contract.py`
- **Baseline:**
  - CL-46 P1-2 (guided DMA results cannot be compared), P1-3 (conditions only as JSON), P2-9 (repeats);
  - mockup errors M3 ("Conditions match" with unknown conditions), M6 (one-batch mean labelled "independent specimens") and M7 (E′ at 25 °C);
  - the approved DMA Analysis mockup: a comparison table, a conditions panel and *Calculate mean*.

## 1. Findings on today's model

| ID | P | Finding (test) |
|---|---|---|
| P1-2 (CL-46) | P1 | **Confirmed.** `list_material_sources()` returns **nothing** for guided DMA records [A1]. `create_material_matrix` rejects guided references [A2]. The publication adapter already loads them, with conditions and provenance [A4], so the comparison can be built on it. |
| P1-3 (CL-46) | P1 | **Confirmed.** Conditions are stored verbatim with no typing: `{"frequency":"1 Hz"}` is accepted [A3]. A frequency in the raw file header is not read into conditions [A3]. That is correct, and the contract keeps it that way. |
| P2-d | P2 | **The rheology comparison precedent must not be copied.** In `compare_rheology_analyses`, the **caller** chooses `required_condition_keys`. Comparing with `["temperature_c"]` alone reports `conditions_matched` even when the frequencies differ (source reading, `rheology_history.py:89–122`). For DMA, the required keys must be fixed by the method, not chosen per request. |
| P2-e | P2 | **No scan identity.** A guided window stores direction and rows but not whether it is the first heating, the cooling or the second heating. The first heating carries processing and thermal history; the second does not. Inferring the scan from labels, order or temperature is not allowed. |
| P2-f | P2 | **No Material level (M1 is gated).** Today's "Sample" is used as the batch. Two samples may be different materials, so **no cross-sample mean is defensible before M1**. |

## 2. Contract

### Structured conditions (inside the existing `conditions_json`; no migration)

| Key | Type | Required for a mean |
|---|---|---|
| `frequency_hz` | number > 0 | yes |
| `deformation_mode` | one of `tension`, `single_cantilever`, `dual_cantilever`, `three_point_bending`, `shear`, `compression` | yes |
| `heating_rate_c_min` | number > 0 (the rate magnitude in the analysed direction) | yes |
| `strain_amplitude_percent`, `atmosphere`, `preload_n` | number / text | recorded and shown, not gated |

Rules for reading these keys:
- **Typed values only.** A key is either `ok`, `not_recorded` or `invalid`.
- **No parsing.** `"1 Hz"` → `invalid`. A non-canonical key such as `frequency` → `not_recorded (unstructured key 'frequency' not interpreted)`.
- **Nothing is read from the file header** or from free text.
- Existing keys stay verbatim; the UI form writes the canonical keys.

### Scan role (per analysis)

The scan role is `first_heating`, `cooling`, `second_heating` or `other`.
- The user declares it explicitly, and it defaults to `not_recorded`.
- It is stored with the analysis (preferred: a new optional key in the immutable analysis config) or in the comparison snapshot. It is never inferred.
- Two windows of **one file** cannot share a role: this is refused.
- The **direction** comes from the saved window, and a mismatch always blocks.

### Selection refusals (no output at all)

A comparison is refused when:
- the same analysis is selected twice;
- two analyses cover the same acquisition window, such as revisions of one window (the user picks one revision);
- a selected analysis is not a DMA temperature ramp.

### Side-by-side (always allowed)

- Every selected source is a row showing its value, status, physical line, direction, scan role and each condition, or "not recorded".
- An unknown condition is displayed as unknown, **never as "match"** (M3).

### Mean (gated)

A mean is computed only when **none** of these blocking reasons applies:
- `not_recorded:<key>` or `invalid:<key>` for any required key, or for the scan role;
- `mismatch:<key>`, `mismatch:direction` or `mismatch:scan_role`;
- `cross_batch_requires_material`: sources come from more than one Sample/batch (until M1);
- `unresolved_repeats:<specimen>`: a specimen has more than one analysis and no repeat policy;
- `fewer_than_two_specimens`.

### Repeats versus independent specimens

| Situation | Meaning | Rule |
|---|---|---|
| ≥ 2 analyses of **one specimen**, same conditions and scan role, from separate acquisitions | repeat acquisition | the user picks **one** or **mean of k**; it counts **once** |
| Heating 1 and heating 2 of one file | different thermal histories, **not** repeats | scan roles differ → mean blocked |
| Different specimens of one Sample | within-batch replicates | statistical unit = specimen |
| Different Samples | different batches, possibly different materials | side-by-side only until M1 |

### Statistics (when the mean is allowed)

The summary contains:
- `level: within_batch` and `statistical_unit: specimen`;
- `n_specimens` and `n_batches = 1`;
- the mean of specimen values;
- `sd` = sample SD across specimens (n − 1), with the dispersion definition stated;
- `n_selected_analyses`;
- `excluded`, listing each excluded source with its reason (for example `not_captured`). An excluded source is never silently dropped.

The label must say "within-batch, n = 2 specimens". It must **not** say "2 independent specimens" (M6).

### Metrics

- **Observed tan δ peak (°C):** an alpha-relaxation candidate, not Tg. It comes from the saved peak, with its physical line.
- **E′ at a target temperature (M7):** the nearest measured row within an explicit tolerance. It shows the actual temperature, the offset and the physical line.
  - outside the tolerance → `outside_tolerance`;
  - equidistant rows → `ambiguous_nearest`;
  - never interpolated.

## 3. Acceptance criteria for the comparison slice

1. **Catalog.** Guided DMA analyses appear in the comparison catalog with their direction, rows and scan role [C1]. Legacy records keep working.
2. **Conditions form.**
   - The measurement dialog has typed fields for the §2 keys, each "not recorded" by default.
   - JSON stays available as an advanced view of the same object.
   - Free text is never parsed. A header hint ("file header says Frequency 1 Hz") may be shown, but it is never applied.
3. **Scan role.** The role is selected when the analysis is saved, as one control with no default. Old records show "not recorded".
4. **Comparison table.**
   - It shows the rows above, with "unknown" in amber and "mismatch" in red.
   - *Calculate mean* is disabled until no blocking reason remains. The disabled state lists the reasons in words.
5. **Repeats.** When a specimen has more than one selected analysis, an inline choice appears: "use one", or "mean of k (counts once)".
6. **Summary.**
   - It states the level, the unit, n, the SD definition and the excluded sources.
   - The export contains the same, plus each source's SHA-256 and physical rows.
   - The snapshot is immutable.
7. **No mutation.** A comparison never changes a record [C2].
8. **Effort target.** Comparing two guided specimens takes at most 5 interactions once their conditions exist.

## 4. Scenario table (hand-written; real stored records)

| Scenario | Expected |
|---|---|
| A1 + B1 (Tα 70, 72; one batch; full conditions; first heating) | mean **71.0**, n = 2 specimens, within-batch |
| A1 + A2 + B1, no policy | blocked: unresolved repeats (A) |
| … with policy "mean of k" for A | **71.25** = mean(70.5, 72), n = 2 (not 3) |
| … with policy "choose A2" | **71.5** |
| A1 + C1 (1 Hz vs 10 Hz) | blocked: mismatch frequency_hz. Rows are shown. |
| A1 + E1 (frequency missing) | blocked: not_recorded frequency_hz |
| A1 + F1 (`"frequency": "1 Hz"`) | blocked: not_recorded, with the unstructured key named |
| A1 + H1 (`"frequency_hz": "1 Hz"`) | blocked: invalid frequency_hz |
| A1 + G1 (frequency only in the file header) | blocked: all three keys not recorded |
| A1 + D1 (second batch) | blocked: cross_batch_requires_material |
| A1 alone | blocked: fewer_than_two_specimens |
| heating 1 + cooling (one file) | blocked: direction and scan-role mismatch |
| heating 1 + heating 2, roles undeclared or declared different | blocked: scan role. Same role declared → **refused**. |
| A1 twice; A1 + its revision | **refused** |
| A1 + B1 + B_low (B's window 20–50 °C misses the peak) | mean 71.0, n = 2, B_low listed as excluded (not_captured) |
| E′ at 25 °C, tolerance 0.5 | exact construction values at physical line 12. 25.2 ± 0.1 → outside tolerance; 25.25 ± 0.5 → ambiguous nearest. |

**Mutation evidence:** each of 3 oracle mutants is killed [B7]:
- unknown conditions counted as compatible;
- a cross-batch mean allowed;
- repeats counted as independent.

## 5. Running and integration

```bash
python -m pytest tests/test_cl48_dma_comparison_contract.py -q
```

**Result today:** 31 passed, 20 skipped (adapters). The full suite gives 1638 passed, 20 skipped.

**Integration:**
1. Cherry-pick the CL-48 commit; it only adds a test file and this doc.
2. Implement `vitrifit2/dma_comparison.py: compare_dma_sources(sources, *, metric="tan_delta_peak_c", target_c=None, tolerance_c=0.5, scan_roles=None, repeat_policy=None)`.
   - It takes `load_material_source` dicts.
   - It refuses with `ValueError` and returns `{rows, blocking, eligible_for_mean, summary}`.
   - Blocking codes are `kind:key` strings, with specimen ids for repeats.

   The C adapters must then pass with **0 skips**.
3. Any rule change is a contract change: for example, scan role optional for single-ramp files, a numeric tolerance on condition equality, or a cross-batch mean before M1. Post it on #6, with the changed scenario rows, before merging.

**Owner decisions:**
- Are frequency, mode and heating rate the right required set? (Strain amplitude is recorded but not gated.)
- Must the scan role be declared for every analysis that enters a mean? (Recommended: yes.)
- Is the within-batch mean acceptable for the pilot, with no cross-batch statistics until M1?
