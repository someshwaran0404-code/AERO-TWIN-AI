"""Intelligent column -> parameter mapper for user-uploaded engine datasets.

The mapper is deliberately *suggestion based*: it uses column-name aliases
and unit suffixes from config/sensor_config.json.  Nothing is applied to
user data until the user confirms the mapping and units in the dashboard.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from config.settings import load_sensor_config

STRUCTURAL = ("engine_id", "cycle", "rul")

# Unit suffixes that commonly appear in exported engineering column names.
_UNIT_SUFFIXES: list[tuple[str, str]] = [
    ("percent", "%"), ("pct", "%"), ("degc", "degC"), ("degf", "degF"), ("degr", "degR"),
    ("deg_c", "degC"), ("deg_f", "degF"), ("kpa", "kPa"), ("mpa", "MPa"), ("pa", "Pa"),
    ("psia", "psia"), ("psi", "psi"), ("bar", "bar"), ("atm", "atm"), ("kgs", "kg/s"),
    ("kg_s", "kg/s"), ("kgh", "kg/h"), ("kg_h", "kg/h"), ("lbh", "lb/h"), ("lbf", "lbf"),
    ("kn", "kN"), ("nm", "N"), ("newton", "N"), ("mms", "mm/s"), ("mm_s", "mm/s"),
    ("ins", "in/s"), ("in_s", "in/s"), ("rpm", "rpm"), ("rads", "rad/s"), ("kft", "kft"),
    ("ft", "ft"), ("m", "m"), ("k", "K"), ("c", "degC"), ("f", "degF"), ("n", "N"),
]


@dataclass
class ParameterSuggestion:
    parameter: str
    column: str | None = None
    unit: str | None = None
    confidence: str = "none"       # high / medium / low / none
    reason: str = ""


@dataclass
class MappingSuggestion:
    structural: dict[str, str | None] = field(default_factory=dict)
    parameters: dict[str, ParameterSuggestion] = field(default_factory=dict)
    unmapped_columns: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "structural": dict(self.structural),
            "parameters": {
                key: {
                    "column": s.column, "unit": s.unit, "confidence": s.confidence, "reason": s.reason
                }
                for key, s in self.parameters.items()
            },
            "unmapped_columns": list(self.unmapped_columns),
        }


@dataclass
class ParameterMapping:
    column: str
    unit: str


@dataclass
class MappingSpec:
    """User-confirmed mapping. Empty parameter dict means 'parameter missing'."""

    structural: dict[str, str | None] = field(default_factory=dict)
    parameters: dict[str, ParameterMapping] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "structural": dict(self.structural),
            "parameters": {k: {"column": v.column, "unit": v.unit} for k, v in self.parameters.items()},
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "MappingSpec":
        params = {
            key: ParameterMapping(column=value["column"], unit=value["unit"])
            for key, value in payload.get("parameters", {}).items()
            if value and value.get("column")
        }
        return cls(structural=dict(payload.get("structural", {})), parameters=params)


def _normalise(name: str) -> str:
    text = str(name).strip().lower()
    text = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", text)       # drop bracketed units
    text = text.replace("°", "deg").replace("%", " pct ")
    text = re.sub(r"[/\\\-.]+", " ", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _compact(name: str) -> str:
    return _normalise(name).replace(" ", "")


def _alias_tokens(alias: str) -> list[str]:
    return [tok for tok in re.split(r"[^a-z0-9]+", alias.lower()) if tok]


def _token_match(column_name: str, alias: str) -> bool:
    col_tokens = _normalise(column_name).split()
    alias_tokens = _alias_tokens(alias)
    if not alias_tokens:
        return False
    # every alias token must match the start of some column token (singular/plural tolerant)
    for a in alias_tokens:
        if not any(tok == a or tok.startswith(a) or a.startswith(tok) and len(tok) >= 3 for tok in col_tokens):
            return False
    return True


class SensorMapper:
    """Suggests mappings between dataset columns and the canonical parameters."""

    def __init__(self, sensor_config: dict[str, Any] | None = None):
        self.config = sensor_config or load_sensor_config()
        self.parameters: dict[str, dict[str, Any]] = self.config["canonical_parameters"]
        self.structural_aliases: dict[str, list[str]] = {
            key: [a.lower() for a in value["aliases"]]
            for key, value in self.config.get("structural_columns", {}).items()
        }

    # ------------------------------------------------------------ utilities
    def parameters_list(self) -> list[str]:
        return list(self.parameters.keys())

    def parameter_label(self, key: str) -> str:
        return self.parameters[key]["label"]

    def si_unit(self, key: str) -> str:
        return self.parameters[key]["si_unit"]

    def units_for(self, key: str) -> list[str]:
        return list(self.parameters[key]["units"].keys())

    def default_unit(self, key: str) -> str:
        return self.parameters[key]["si_unit"]

    def conversion(self, key: str, unit: str) -> tuple[float, float]:
        table = self.parameters[key]["units"]
        if unit not in table:
            raise KeyError(f"unit '{unit}' is not supported for parameter '{key}'")
        entry = table[unit]
        return float(entry["factor"]), float(entry["offset"])

    def convert(self, key: str, values, unit: str):
        """Convert values in ``unit`` to the canonical SI unit."""
        factor, offset = self.conversion(key, unit)
        return values * factor + offset

    def to_si(self, key: str, value: float, unit: str) -> float:
        factor, offset = self.conversion(key, unit)
        return value * factor + offset

    def from_si(self, key: str, value_si: float, unit: str) -> float:
        factor, offset = self.conversion(key, unit)
        return (value_si - offset) / factor

    # ------------------------------------------------------------- guessing
    def infer_unit_from_name(self, key: str, column_name: str) -> str | None:
        """Infer the unit from a suffix such as ``EGT_C`` or ``P3 [kPa]``."""
        text = str(column_name).strip().lower()
        compact = re.sub(r"[^a-z0-9%/]+", "", text)
        allowed = self.parameters[key]["units"]
        # explicit bracket unit e.g. "P30 (psia)" or "EGT [degC]"
        bracket = re.search(r"[\[(]([^\])]+)[\])]\s*$", text)
        if bracket:
            candidate = bracket.group(1).strip()
            for unit in allowed:
                if candidate.lower() == unit.lower():
                    return unit
        for suffix, unit in sorted(_UNIT_SUFFIXES, key=lambda item: -len(item[0])):
            if unit not in allowed:
                continue
            if compact.endswith(suffix) and len(compact) > len(suffix):
                # avoid matching single-letter suffixes inside a word such as "temp"
                if suffix in ("c", "f", "k", "m", "n") and not re.search(
                    rf"[_\- ]{suffix}$|\[{re.escape(suffix)}\]$", text
                ):
                    continue
                return unit
        if compact in ("mach", "machnumber", "mn"):
            return "-" if "-" in allowed else None
        return None

    def guess_structural(self, column_name: str) -> tuple[str | None, str]:
        norm = _normalise(column_name)
        compact = _compact(column_name)
        for key in STRUCTURAL:
            aliases = self.structural_aliases.get(key, [])
            for alias in aliases:
                if norm == alias or compact == alias.replace(" ", ""):
                    return key, f"exact alias '{alias}'"
        for key in STRUCTURAL:
            for alias in self.structural_aliases.get(key, []):
                if " " not in alias and len(alias) >= 4 and _token_match(column_name, alias):
                    return key, f"token match '{alias}'"
        return None, ""

    def guess_parameter(self, column_name: str) -> tuple[str | None, str | None, str, str]:
        """Return (parameter, unit, confidence, reason) for one column."""
        norm = _normalise(column_name)
        compact = _compact(column_name)
        # Compact column name with a trailing unit suffix removed, e.g. "P3_kPa" ->
        # "p3", "OilTemp_C" -> "oiltemp", "OilPress_bar" -> "oilpress".
        suffix_bases: list[str] = []
        for suffix, _unit in sorted(_UNIT_SUFFIXES, key=lambda item: -len(item[0])):
            s = suffix.replace("_", "")
            if len(compact) > len(s) and compact.endswith(s):
                base = compact[: -len(s)]
                if base not in suffix_bases:
                    suffix_bases.append(base)
        best: tuple[int, str | None, str | None, str, str] | None = None
        for key, meta in self.parameters.items():
            aliases = [a.lower() for a in meta.get("aliases", [])]
            for alias in aliases:
                alias_compact = alias.replace(" ", "")
                score = 0
                confidence = "low"
                reason = ""
                if norm == alias or compact == alias_compact:
                    score, confidence, reason = 3, "high", f"exact alias '{alias}'"
                elif alias_compact in suffix_bases:
                    score, confidence, reason = 3, "high", f"alias '{alias}' with unit suffix"
                elif len(alias_compact) >= 3 and (
                    norm.startswith(alias) or norm.endswith(" " + alias)
                ) and len(norm) - len(alias) <= 12:
                    score, confidence, reason = 2, "medium", f"starts/ends with alias '{alias}'"
                elif len(alias_compact) >= 4 and " " not in alias and _token_match(column_name, alias):
                    score, confidence, reason = 1, "medium", f"token match '{alias}'"
                if best is None or score > best[0]:
                    best = (score, key, alias, confidence, reason)
        if best is None or best[0] == 0:
            return None, None, "none", ""
        _, key, _, confidence, reason = best
        unit = self.infer_unit_from_name(key, column_name) or self.default_unit(key)
        return key, unit, confidence, reason

    def suggest(self, columns: list[str]) -> MappingSuggestion:
        suggestion = MappingSuggestion(structural={key: None for key in STRUCTURAL})
        for key, meta in self.parameters.items():
            suggestion.parameters[key] = ParameterSuggestion(parameter=key)

        used: set[str] = set()
        # Pass 1: structural columns (exact matches first)
        for column in columns:
            key, reason = self.guess_structural(column)
            if key and suggestion.structural.get(key) is None:
                suggestion.structural[key] = column
                used.add(column)

        # Pass 2: parameters. Evaluate every (column, parameter) pair and assign greedily
        # by confidence so that e.g. "EGT_C" is not stolen by a weaker generic alias.
        candidates: list[tuple[int, str, str, str, str, str]] = []
        confidence_rank = {"high": 3, "medium": 2, "low": 1, "none": 0}
        for column in columns:
            if column in used:
                continue
            key, unit, confidence, reason = self.guess_parameter(column)
            if key:
                candidates.append((confidence_rank[confidence], column, key, unit or self.default_unit(key), confidence, reason))
        candidates.sort(key=lambda item: (-item[0], columns.index(item[1])))
        for _, column, key, unit, confidence, reason in candidates:
            if column in used:
                continue
            if suggestion.parameters[key].column is not None:
                continue
            suggestion.parameters[key] = ParameterSuggestion(
                parameter=key, column=column, unit=unit, confidence=confidence, reason=reason
            )
            used.add(column)

        suggestion.unmapped_columns = [c for c in columns if c not in used]
        return suggestion

    def validate_mapping(self, mapping: MappingSpec, columns: list[str]) -> list[str]:
        """Return a list of human-readable validation problems (empty = valid)."""
        problems: list[str] = []
        seen_columns: dict[str, str] = {}
        for role, column in mapping.structural.items():
            if column:
                if column not in columns:
                    problems.append(f"{role}: column '{column}' does not exist in the dataset")
                elif column in seen_columns:
                    problems.append(
                        f"column '{column}' is assigned to both '{seen_columns[column]}' and '{role}'"
                    )
                else:
                    seen_columns[column] = role
        for key, entry in mapping.parameters.items():
            if key not in self.parameters:
                problems.append(f"unknown parameter '{key}'")
                continue
            if entry.column not in columns:
                problems.append(f"{key}: column '{entry.column}' does not exist in the dataset")
                continue
            if entry.column in seen_columns:
                problems.append(
                    f"column '{entry.column}' is assigned to both '{seen_columns[entry.column]}' and '{key}'"
                )
            seen_columns[entry.column] = key
            if entry.unit not in self.parameters[key]["units"]:
                problems.append(f"{key}: unit '{entry.unit}' is not supported")
        if not mapping.parameters:
            problems.append("no measurement parameters mapped: at least one parameter is required")
        return problems

    def missing_parameters(self, mapping: MappingSpec) -> list[str]:
        return [key for key in self.parameters if key not in mapping.parameters]
