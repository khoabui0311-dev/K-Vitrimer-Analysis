"""Shear-specific header checks shared by the workbook and CSV adapters."""
import re

from .frequency_header import check_frequency_header
from .header_units import check_declared


def reject_underflow(text, value):
    """Text such as 1e-400 is not a measured zero."""
    if value == 0 and any(c.isdecimal() and int(c) for c in text.lower().split("e")[0]):
        raise ValueError(f"Nonzero value {text.strip()} underflowed to zero")
    return value


def shear_header(name, unit, role):
    """Refuse explicit conflicting measurements. Missing labels require manual mapping."""
    if not isinstance(name, str):
        raise ValueError("Choose a column name for each shear quantity")
    title = name.strip().replace("′", "'").replace("’", "'").replace("″", "''").replace('"', "''")
    if re.search(r"(?:^|[^a-z])e\s*'|^Epp?(?:\b|_)|tensile|extensional|epsilon|[εϵ]", title, re.I):
        raise ValueError("Use shear quantities. Tensile data cannot be mapped as G′ or G″.")
    prime = re.search(r"(?:^|[^a-z])g\s*('+)", title, re.I)
    primes = len(prime[1]) if prime else 0
    if ((role == "storage_modulus" and
         (primes == 2 or re.search(r"^Gpp(?:\b|_)|\bloss\b", title, re.I))) or
            (role == "loss_modulus" and
             (primes == 1 or re.search(r"^Gp(?:\b|_)|\bstorage\b", title, re.I)))):
        raise ValueError("G′ and G″ labels conflict with their mapped roles")
    if re.search(r"(?:[\[(]\s*|_)(?:psi|bar|mbar|rpm|rps|dyn/cm2|dyn/cm²|Hz/s|rad/min)\s*[])]?$",
                 name, re.I):
        raise ValueError(f"Unsupported source unit in {name}")
    if unit in ("Hz", "rad/s"):
        check_frequency_header(name, unit)
    return check_declared(name, unit, role)
