"""
Exact numbers for the algebraic views.

Every coefficient is held as a :class:`fractions.Fraction` so that the
conversions are exact and what a student sees is what the arithmetic did:
``1/3`` stays ``1/3`` instead of becoming ``0.3333``.
"""

from fractions import Fraction
from typing import Dict, Optional, Union

Number = Union[int, float, Fraction]

# Floats arriving from PuLP or an MPS file are binary approximations of what
# the user typed.  A float is read back as the simplest fraction that rounds
# to it (0.1 -> 1/10, 1/3 -> 1/3); if no small fraction is that close, the
# float's shortest decimal spelling is taken exactly (0.333333 -> 333333/10^6).
_MAX_DENOMINATOR = 10**6
_REL_TOL = 1e-12

_cache: Dict[float, Fraction] = {}


def to_fraction(value: Number) -> Fraction:
    """Convert an int, float or Fraction to an exact Fraction."""
    if isinstance(value, Fraction):
        return value
    if isinstance(value, bool):
        return Fraction(int(value))
    if isinstance(value, int):
        return Fraction(value)
    x = float(value)
    hit = _cache.get(x)
    if hit is not None:
        return hit
    if x != x or x in (float("inf"), float("-inf")):
        raise ValueError(f"cannot represent {x!r} as an exact number")
    if x.is_integer():
        frac = Fraction(int(x))
    else:
        frac = Fraction(x).limit_denominator(_MAX_DENOMINATOR)
        if abs(float(frac) - x) > _REL_TOL * max(1.0, abs(x)):
            frac = Fraction(repr(x))
    if len(_cache) < 100_000:
        _cache[x] = frac
    return frac


def to_optional_fraction(value: Optional[Number]) -> Optional[Fraction]:
    """Like :func:`to_fraction` but keeps ``None`` and maps ±inf to ``None``."""
    if value is None:
        return None
    if isinstance(value, float) and value in (float("inf"), float("-inf")):
        return None
    return to_fraction(value)


def _terminating_decimal(frac: Fraction, max_places: int = 6) -> Optional[str]:
    """Return an exact decimal spelling if the fraction has a short one."""
    den = frac.denominator
    twos = fives = 0
    while den % 2 == 0:
        den //= 2
        twos += 1
    while den % 5 == 0:
        den //= 5
        fives += 1
    if den != 1:
        return None
    places = max(twos, fives)
    if places > max_places:
        return None
    scaled = abs(frac.numerator) * (10**places) // frac.denominator
    whole, part = divmod(scaled, 10**places)
    sign = "-" if frac < 0 else ""
    return f"{sign}{whole}.{str(part).rjust(places, '0')}"


def fmt_number(value: Number) -> str:
    """Plain-text spelling with a true minus sign: ``3``, ``0.25``, ``1/3``, ``−7/6``."""
    frac = to_fraction(value)
    if frac.denominator == 1:
        text = str(frac.numerator)
    else:
        dec = _terminating_decimal(frac)
        text = dec if dec is not None else f"{frac.numerator}/{frac.denominator}"
    return text.replace("-", "−")


def latex_number(value: Number) -> str:
    """LaTeX spelling: ``3``, ``0.25``, ``\\frac{1}{3}``, ``-\\frac{7}{6}``."""
    frac = to_fraction(value)
    if frac.denominator == 1:
        return str(frac.numerator)
    dec = _terminating_decimal(frac)
    if dec is not None:
        return dec
    sign = "-" if frac < 0 else ""
    return f"{sign}\\frac{{{abs(frac.numerator)}}}{{{frac.denominator}}}"


def json_number(value: Optional[Number]):
    """JSON-safe exact value: an int when integral, else the string ``"p/q"``."""
    if value is None:
        return None
    frac = to_fraction(value)
    if frac.denominator == 1:
        return frac.numerator
    return f"{frac.numerator}/{frac.denominator}"


def from_json_number(value) -> Optional[Fraction]:
    """Inverse of :func:`json_number`."""
    if value is None:
        return None
    if isinstance(value, str):
        return Fraction(value)
    return to_fraction(value)
