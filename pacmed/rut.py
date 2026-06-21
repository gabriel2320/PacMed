from __future__ import annotations

from dataclasses import dataclass
import re


RUT_RE = re.compile(
    r"(?ix)"
    r"(?:\b(?:rut|run|c\.?\s*i\.?|cedula|c[eé]dula)\b\s*[:#]?\s*)?"
    r"(?P<body>\d{1,2}\.?\d{3}\.?\d{3}|\d{7,8})"
    r"\s*-?\s*"
    r"(?P<dv>[0-9kK])\b"
)


@dataclass(frozen=True)
class RutMatch:
    rut_norm: str
    body: str
    dv: str
    start: int
    end: int
    context: str


def calculate_dv(body: str) -> str:
    digits = [int(ch) for ch in re.sub(r"\D", "", body)]
    total = 0
    factor = 2
    for digit in reversed(digits):
        total += digit * factor
        factor = 2 if factor == 7 else factor + 1
    result = 11 - (total % 11)
    if result == 11:
        return "0"
    if result == 10:
        return "K"
    return str(result)


def normalize_rut(value: str) -> str | None:
    cleaned = value.strip().replace(".", "").replace(" ", "").upper()
    if "-" in cleaned:
        body, dv = cleaned.rsplit("-", 1)
    else:
        body, dv = cleaned[:-1], cleaned[-1:]
    body = re.sub(r"\D", "", body)
    dv = dv.strip().upper()
    if not body or not dv:
        return None
    if not validate_rut_parts(body, dv):
        return None
    return f"{int(body)}-{dv}"


def validate_rut_parts(body: str, dv: str) -> bool:
    body_digits = re.sub(r"\D", "", body)
    if len(body_digits) < 7 or len(body_digits) > 8:
        return False
    if int(body_digits) < 1000000:
        return False
    return calculate_dv(body_digits) == dv.upper()


def validate_rut(value: str) -> bool:
    return normalize_rut(value) is not None


def mask_rut(rut_norm: str) -> str:
    body, dv = rut_norm.split("-", 1)
    return f"***{body[-4:]}-{dv}"


def find_ruts(text: str, context_chars: int = 80) -> list[RutMatch]:
    matches: list[RutMatch] = []
    seen: set[tuple[str, int]] = set()
    for match in RUT_RE.finditer(text):
        body = re.sub(r"\D", "", match.group("body"))
        dv = match.group("dv").upper()
        if not validate_rut_parts(body, dv):
            continue
        rut_norm = f"{int(body)}-{dv}"
        key = (rut_norm, match.start())
        if key in seen:
            continue
        seen.add(key)
        start = max(0, match.start() - context_chars)
        end = min(len(text), match.end() + context_chars)
        context = " ".join(text[start:end].split())
        matches.append(
            RutMatch(
                rut_norm=rut_norm,
                body=str(int(body)),
                dv=dv,
                start=match.start(),
                end=match.end(),
                context=context,
            )
        )
    return matches

