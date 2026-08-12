"""OpenRx Opioid Safety Trajectory — longitudinal opioid safety assessment.

Extends substance_related_risk; does not create a parallel clinical framework.
"""

from backend.services.knowledge.substance_related_risk.opioid_trajectory.engine import (
    assess_opioid_safety_trajectory,
)
from backend.services.knowledge.substance_related_risk.opioid_trajectory.history import (
    get_opioid_trajectory_history,
)
from backend.services.knowledge.substance_related_risk.opioid_trajectory.ml_features import (
    OPIOID_ML_FEATURE_VERSION,
    OPIOID_ML_FEATURE_VERSION_V2,
    INCIDENT_OUD_180D_STUDY,
    build_ml_feature_snapshot_v1,
    build_ml_feature_snapshot_v2,
    list_ml_feature_names_v2,
)
from backend.services.knowledge.substance_related_risk.opioid_trajectory.pain_function import (
    build_pain_function_features,
)
from backend.services.knowledge.substance_related_risk.opioid_trajectory.predictor import (
    DisabledOpioidRiskPredictor,
    OpioidRiskPredictor,
)
from backend.services.knowledge.substance_related_risk.opioid_trajectory.store import (
    init_opioid_trajectory_db,
)

__all__ = [
    "OPIOID_ML_FEATURE_VERSION",
    "OPIOID_ML_FEATURE_VERSION_V2",
    "INCIDENT_OUD_180D_STUDY",
    "assess_opioid_safety_trajectory",
    "build_ml_feature_snapshot_v1",
    "build_ml_feature_snapshot_v2",
    "build_pain_function_features",
    "list_ml_feature_names_v2",
    "DisabledOpioidRiskPredictor",
    "get_opioid_trajectory_history",
    "init_opioid_trajectory_db",
    "OpioidRiskPredictor",
]
