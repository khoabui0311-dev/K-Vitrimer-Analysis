"""Shear-specific header checks shared by the workbook and CSV adapters."""
import re

from .header_units import check_declared

_DECLARED = re.compile(r"(?:[\[(]\s*([^)\]]+?)\s*[)\]]|_([^\s_]+))\s*$")
_RAD_S = re.compile(r"rad(?:ians?)?(?:/s(?:ec)?|s(?:ec)?\^?[-−⁻][1¹])", re.I)
# Case-sensitive: mHz and MHz differ. Bare 1/s stays with the researcher's choice.
_OTHER_FREQUENCY = re.compile(r"(?:[mMGTnuµμ]Hz|(?:deg|°)(?:/s|s[-⁻][1¹])|rev/s|r/s|(?:1|rev|r|cycles)/min|min\^?[-−⁻][1¹])")


def _check_frequency(name, unit):
    """Refuse an explicit header that contradicts Hz or rad/s. Never infer a unit."""
    match = _DECLARED.search(name)
    declared = re.sub(r"[\s·⋅.*]", "", (match[1] or match[2]) if match else "")
    if _OTHER_FREQUENCY.fullmatch(declared):
        raise ValueError(f"Unsupported source unit in {name}. Convert the column to Hz or rad/s first.")
    angular = _RAD_S.fullmatch(declared) or (
        declared != "Hz" and re.search(r"angular[\s_-]*freq|(?:^|[^a-z])omega(?:[^a-z]|$)|[ωΩ]", name, re.I))
    if unit == "Hz" and angular:
        raise ValueError(f"Column '{name}' is an angular frequency but the chosen unit is Hz; "
                         "choose rad/s or correct the column name.")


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
        _check_frequency(name, unit)
    return check_declared(name, unit, role)
