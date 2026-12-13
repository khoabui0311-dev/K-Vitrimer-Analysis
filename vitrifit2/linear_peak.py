"""Two-anchor linear baseline and signed trapezoid area from the CL-17 reference.

The caller supplies strictly monotone coordinates, inclusive indices and the
sign of the requested extremum. Widths are positive in either acquisition
direction. No signal-specific units or event assignments are inferred here.
"""


def linear_peak(x, y, a, b, c, d, sign, tol):
    slope = (y[b] - y[a]) / (x[b] - x[a])
    corrected = [sign * (y[i] - (y[a] + slope * (x[i] - x[a]))) for i in range(c, d + 1)]
    best = max(corrected)
    ties = [i for i, v in enumerate(corrected) if abs(v - best) <= tol * max(abs(v), abs(best))]
    if len(ties) != 1:
        raise ValueError("band extremum is not unique within the stated tolerance")
    k = ties[0]
    if k in (0, len(corrected) - 1):
        raise ValueError("band extremum lies on the first or last band row (not interior)")
    if best <= 0:
        raise ValueError("no positive baseline-corrected feature")
    area = sum((u + v) * abs(x[j + 1] - x[j]) / 2
               for j, (u, v) in enumerate(zip(corrected, corrected[1:]), c))
    return slope, corrected, best, k, area
