"""JASCO spectra (.jws) with one channel.

The file is an OLE compound file. `DataInfo` holds the number of points and the first and last position, `Y-Data` the signal as
32-bit numbers. JASCO publishes no description of it. The layout was found by comparing files with the text export of the same
spectra, so everything that does not fit it is refused. The unit codes are not understood, so no unit is stated.
"""
from __future__ import annotations

import math
import struct

SUFFIXES = (".jws",)
_MAGIC = bytes.fromhex("d0cf11e0a1b11ae1")
_END = 0xFFFFFFFA  # sector numbers from here on are marks
MAX_POINTS = 100_000


def _streams(data: bytes) -> dict[str, bytes]:
    """The named streams of an OLE compound file."""
    size, mini = (1 << s for s in struct.unpack_from("<HH", data, 30))
    if size not in (512, 4096) or mini != 64:
        raise ValueError("sector size")
    n_fat, first_dir, _, cutoff, first_minifat = struct.unpack_from("<IIIII", data, 44)
    if n_fat > 109:
        raise ValueError("too large")

    def sector(i):
        part = data[(i + 1) * size:(i + 2) * size]
        if not part:
            raise ValueError("missing sector")
        return part

    def chain(i, table, get):
        out, seen = [], 0
        while i < _END:
            out.append(get(i))
            i, seen = table[i], seen + 1
            if seen > len(table):
                raise ValueError("endless chain")
        return b"".join(out)

    fat = [v for i in struct.unpack_from("<109I", data, 76)[:n_fat] for v in struct.unpack(f"<{size // 4}I", sector(i).ljust(size, b"\xff"))]
    table = chain(first_minifat, fat, sector)
    minifat = struct.unpack(f"<{len(table) // 4}I", table)
    directory, entries = chain(first_dir, fat, sector), []
    for at in range(0, len(directory) - 127, 128):
        length, kind = struct.unpack_from("<HB", directory, at + 64)
        start, count = struct.unpack_from("<IQ", directory, at + 116)
        entries.append((directory[at:at + max(0, min(length, 64) - 2)].decode("utf-16-le"), kind, start, count & 0xFFFFFFFF))
    small = chain(entries[0][2], fat, sector)
    return {name: (chain(start, minifat, lambda i: small[i * mini:(i + 1) * mini]) if count < cutoff else chain(start, fat, sector))[:count]
            for name, kind, start, count in entries if kind == 2}


def read(name: str, data: bytes) -> list[dict]:
    refusal = ValueError(f"{name} is not a JASCO file that VitriFit can read. Export the spectrum as text (.csv or .txt) in the JASCO software.")
    if not data.startswith(_MAGIC):
        raise refusal
    try:
        streams = _streams(data)
        info, raw = streams["DataInfo"], streams["Y-Data"]
        channels, points = struct.unpack_from("<I4xI", info, 12)
        first, last, step = struct.unpack_from("<3d", info, 24)
        fits = (channels == 1 and 2 <= points <= MAX_POINTS and len(raw) == 4 * points and all(map(math.isfinite, (first, last, step)))
                and first != last and math.isclose(abs(last - first), abs(step) * (points - 1), rel_tol=1e-6))
        signal = struct.unpack(f"<{points}f", raw) if fits else ()
    except (KeyError, IndexError, struct.error, UnicodeDecodeError, ValueError):
        raise refusal from None
    if not fits or not all(map(math.isfinite, signal)):
        raise refusal
    width = (last - first) / (points - 1)
    cells = [["Position", "Signal"]] + [[repr(first + i * width), repr(y)] for i, y in enumerate(signal)]
    return [{"sheet": "Spectrum", "cells": cells, "notes": [
        "JASCO file: the positions are calculated from the first and last one, as the file lists none. It does not state its units in a way VitriFit can read."]}]
