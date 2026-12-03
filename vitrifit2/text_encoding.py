"""Strict text decoding; decoding never replaces the archived source bytes."""


def decode_instrument_text(raw: bytes, encoding: str) -> str:
    if raw.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
        raise ValueError("UTF-32 is not supported; export UTF-8 or BOM-marked UTF-16")
    has_utf16_bom = raw.startswith((b"\xff\xfe", b"\xfe\xff"))
    if encoding == "utf-16":
        if not has_utf16_bom:
            raise ValueError("UTF-16 requires a byte-order mark (BOM); no byte order is guessed")
    elif has_utf16_bom or b"\x00" in raw:
        raise ValueError("UTF-16/NUL bytes found; choose UTF-16 (BOM required) for a UTF-16 export")
    if encoding == "windows-1252" and raw.startswith(b"\xef\xbb\xbf"):
        raise ValueError("UTF-8 BOM found; choose UTF-8 with BOM")
    try:
        text = raw.decode(encoding, errors="strict")
    except UnicodeError:
        raise ValueError("Cannot decode under the declared encoding") from None
    if "\x00" in text:
        raise ValueError("NUL characters are not supported in instrument text")
    return text
