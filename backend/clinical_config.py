"""Load clinical configuration — built-in engine defaults (no JSON catalog)."""

from __future__ import annotations

from functools import lru_cache

from backend.engine_defaults import calculator_config, heuristic_config


@lru_cache(maxsize=32)
def get_calculator(calculator_id: str) -> dict | None:
    return calculator_config(calculator_id)


@lru_cache(maxsize=32)
def get_heuristic(key: str) -> dict | list | None:
    return heuristic_config(key)


def pediatric_age_max() -> int | None:
    cfg = get_heuristic("pediatric_dosing") or {}
    return int(cfg["pediatric_age_max"]) if isinstance(cfg, dict) and "pediatric_age_max" in cfg else 17


def pill_burden_config() -> dict:
    return get_heuristic("pill_burden") or {
        "polypharmacy_threshold": 5,
        "high_burden_threshold": 10,
        "score_per_extra_pill_penalty": 8,
    }


def hepatic_severity_config() -> dict:
    return get_heuristic("hepatic_severity") or {}


def payne_calcium_config() -> dict:
    return get_heuristic("payne_calcium") or {
        "normal_albumin_g_dl": 4.0,
        "correction_factor": 0.8,
    }


def parser_fallback_config() -> dict:
    cfg = get_heuristic("parser_fallbacks")
    if isinstance(cfg, dict) and cfg.get("toxic_threshold_multiplier") is not None:
        return cfg
    return {"toxic_threshold_multiplier": 1.5}


def tdm_lab_keys() -> list[str]:
    cfg = get_heuristic("tdm_lab_keys") or {}
    return list(cfg.get("keys") or []) if isinstance(cfg, dict) else []


def diabetes_condition_keywords() -> list[str]:
    cfg = get_heuristic("diabetes_condition_keywords")
    if isinstance(cfg, dict):
        return list(cfg.get("keywords") or [])
    return list(cfg or [])
