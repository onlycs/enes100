from math import atan2, cos, pi, sin

RAW = False

TAG_HEIGHT = 0.142

READINGS_1120 = [
    (0.5, 1.0, pi / 2, 0.482, 0.912, 3.14),
    (0.5, 1.0, 3 * pi / 2, 0.18, 1.04, 0.02),
    (3.0, 1.0, pi / 2, 3.245, 0.92, 3.10),
    (3.0, 1.0, 3 * pi / 2, 2.92, 1.07, 0.02),
    (3.0, 1.5, pi / 2, 3.25, 1.55, 3.14),
    (0.5, 0.5, 3 * pi / 2, 0.16, 0.47, 6.245),
]

READINGS_1201 = [
    (3.0, 1.5, pi / 2, 3.30, 1.53, 3.13),
    (0.5, 1.0, pi / 2, 0.53, 0.97, 3.13),
    (0.5, 1.0, 3 * pi / 2, 0.21, 1.11, 6.27),
]

READINGS = READINGS_1201


def _wrap(a: float) -> float:
    return (a + pi) % (2 * pi) - pi


def _solve(m: list[list[float]], v: list[float]) -> list[float] | None:
    """Gaussian elimination with partial pivoting. None if singular."""
    n = len(v)
    m = [row[:] + [v[i]] for i, row in enumerate(m)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[piv][col]) < 1e-9:
            return None
        m[col], m[piv] = m[piv], m[col]
        for r in range(n):
            if r != col:
                f = m[r][col] / m[col][col]
                for c in range(col, n + 1):
                    m[r][c] -= f * m[col][c]
    return [m[i][n] / m[i][i] for i in range(n)]


def _least_squares(rows: list[list[float]], rhs: list[float]) -> list[float] | None:
    n = len(rows[0])
    ata = [[sum(r[i] * r[j] for r in rows) for j in range(n)] for i in range(n)]
    atb = [sum(r[i] * b for r, b in zip(rows, rhs)) for i in range(n)]
    return _solve(ata, atb)


def _rows(readings, scale_cols):
    """Least-squares rows for [ax, ay, *scales, ox, oy] given the true (placed) heading.

    scale_cols: 0 = no scale (k = 1), 1 = shared k, 2 = separate kx, ky.
    """
    rows, rhs = [], []
    for tx, ty, th, rx, ry, _ in readings:
        ch, sh = cos(th), sin(th)
        if scale_cols == 2:
            rows += [[1.0, 0.0, rx, 0.0, ch, -sh], [0.0, 1.0, 0.0, ry, sh, ch]]
            rhs += [tx, ty]
        elif scale_cols == 1:
            rows += [[1.0, 0.0, rx, ch, -sh], [0.0, 1.0, ry, sh, ch]]
            rhs += [tx, ty]
        else:
            rows += [[1.0, 0.0, ch, -sh], [0.0, 1.0, sh, ch]]
            rhs += [tx - rx, ty - ry]
    return rows, rhs


def _plausible(k: float) -> bool:
    return 0.5 < k <= 1.0


def fit(readings=READINGS):
    """Returns (heading_offset, (ax, ay), (kx, ky), (ox, oy)).

    Uses separate x/y scales when the readings spread in both x and y, otherwise one
    shared scale, otherwise no scale (a constant correction) for readings from one spot.
    """
    s = sum(sin(_wrap(t - r)) for _, _, t, _, _, r in readings)
    c = sum(cos(_wrap(t - r)) for _, _, t, _, _, r in readings)
    heading_offset = atan2(s, c)

    sol = _least_squares(*_rows(readings, 2))
    if sol is not None and _plausible(sol[2]) and _plausible(sol[3]):
        ax, ay, kx, ky, ox, oy = sol
        return heading_offset, (ax, ay), (kx, ky), (ox, oy)

    sol = _least_squares(*_rows(readings, 1))
    if sol is not None and _plausible(sol[2]):
        ax, ay, k, ox, oy = sol
        return heading_offset, (ax, ay), (k, k), (ox, oy)

    sol = _least_squares(*_rows(readings, 0))
    if sol is None:
        raise ValueError("calibration READINGS can't determine the tag offset")
    ax, ay, ox, oy = sol
    return heading_offset, (ax, ay), (1.0, 1.0), (ox, oy)


HEADING_OFFSET, A, K, OFFSET = fit()


def describe() -> str:
    """Human-readable summary of the fitted calibration."""
    parts = []
    for axis, a, k in (("x", A[0], K[0]), ("y", A[1], K[1])):
        if k < 1.0:
            parts.append(f"{axis}:scl {k:.3f} -> {a / (1 - k):.2f}")
        else:
            parts.append(f"{axis}:shf {a:+.3f}")

    return (
        f"dθ={HEADING_OFFSET:.3f}, "
        + f"dr=({OFFSET[0]:.3f},{OFFSET[1]:.3f})m, "
        + ", ".join(parts)
    )
