"""
Application configuration entry point.

Re-exports built-in clinical defaults and heuristic tuning values.
"""

from backend.clinical_config import (  # noqa: F401
    diabetes_condition_keywords,
    get_calculator,
    get_heuristic,
    hepatic_severity_config,
    parser_fallback_config,
    payne_calcium_config,
    pediatric_age_max,
    pill_burden_config,
    tdm_lab_keys,
)
from backend.engine_defaults import (  # noqa: F401
    calculator_config,
    heuristic_config,
    rxclass_keyword_group,
)
