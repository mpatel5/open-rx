"""Research-only dataset builder / local export for future ML.

Not invoked during clinical analysis. Does not invent labels.
Does not transmit data externally. CSV + JSONL only (no parquet dependency).
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from backend.services.knowledge.substance_related_risk.opioid_trajectory.ml_features import (
    OPIOID_ML_FEATURE_VERSION_V2,
)
from backend.services.knowledge.substance_related_risk.opioid_trajectory.outcomes import (
    PredictionTarget,
    first_research_proposal_target,
    unlabeled_row_stub,
)
from backend.services.knowledge.substance_related_risk.opioid_trajectory.store import (
    get_opioid_trajectory_store,
)

# Fields that must never appear in default research exports.
_DIRECT_IDENTIFIER_KEYS = frozenset({"patient_id"})


def build_opioid_prediction_dataset(
    *,
    target: str = "incident_oud",
    horizon_days: int = 180,
    feature_version: str = OPIOID_ML_FEATURE_VERSION_V2,
    require_labels: bool = False,
    include_direct_patient_id: bool = False,
) -> dict[str, Any]:
    """Join persisted ML feature snapshots with optionally supplied validated labels.

    If labels are absent, returns unlabeled feature rows (outcome_occurred=null).
    Never fabricates positive/negative labels.
    """
    prediction_target = PredictionTarget(outcome=target, horizon_days=horizon_days)
    store = get_opioid_trajectory_store()
    snapshots = store.list_ml_snapshots(feature_version=feature_version)
    labels = store.list_outcome_labels(
        outcome=prediction_target.outcome,
        horizon_days=prediction_target.horizon_days,
    )
    label_index = {
        (row["patient_id"], row["prediction_date"]): row for row in labels
    }

    rows: list[dict[str, Any]] = []
    for snap in snapshots:
        features = dict(snap.get("features") or {})
        patient_id = snap.get("patient_id")
        prediction_date = snap.get("prediction_date")
        label = label_index.get((patient_id, prediction_date))
        if require_labels and label is None:
            continue
        if label is None:
            label_payload = unlabeled_row_stub(
                patient_id=patient_id,
                prediction_date=str(prediction_date),
                target=prediction_target,
            )
        else:
            label_payload = {
                "outcome": label.get("outcome"),
                "horizon_days": label.get("horizon_days"),
                "outcome_occurred": label.get("outcome_occurred"),
                "outcome_date": label.get("outcome_date"),
                "label_source": label.get("label_source"),
                "label_version": label.get("label_version"),
                "labeled": True,
            }

        row = {
            "research_subject_key": snap.get("research_subject_key"),
            "prediction_date": prediction_date,
            "observation_start": snap.get("observation_start") or features.get("observation_start"),
            "observation_end": snap.get("observation_end") or features.get("observation_end"),
            "feature_version": feature_version,
            **{k: v for k, v in features.items() if k not in {"patient_id"}},
            **label_payload,
        }
        if include_direct_patient_id:
            row["patient_id"] = patient_id
        else:
            row.pop("patient_id", None)
            # Ensure features dict patient_id not reintroduced.
            for key in list(row.keys()):
                if key in _DIRECT_IDENTIFIER_KEYS and not include_direct_patient_id:
                    row.pop(key, None)
        rows.append(row)

    return {
        "target": prediction_target.to_dict(),
        "feature_version": feature_version,
        "row_count": len(rows),
        "labeled_row_count": sum(1 for row in rows if row.get("labeled")),
        "unlabeled_row_count": sum(1 for row in rows if not row.get("labeled")),
        "include_direct_patient_id": include_direct_patient_id,
        "privacy_note": (
            "Research export uses research_subject_key by default. "
            "Real clinical research datasets require privacy/governance controls."
        ),
        "clinical_runtime_note": (
            "This builder is research-only and is not invoked during clinical analysis."
        ),
        "first_research_proposal": first_research_proposal_target().to_dict(),
        "rows": rows,
    }


def export_opioid_prediction_dataset(
    output_path: str | Path,
    *,
    fmt: str = "jsonl",
    target: str = "incident_oud",
    horizon_days: int = 180,
    feature_version: str = OPIOID_ML_FEATURE_VERSION_V2,
    require_labels: bool = False,
    include_direct_patient_id: bool = False,
) -> dict[str, Any]:
    """Write local CSV or JSONL. Does not call external services."""
    dataset = build_opioid_prediction_dataset(
        target=target,
        horizon_days=horizon_days,
        feature_version=feature_version,
        require_labels=require_labels,
        include_direct_patient_id=include_direct_patient_id,
    )
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fmt_normalized = fmt.lower().strip()
    if fmt_normalized == "jsonl":
        with path.open("w", encoding="utf-8") as handle:
            for row in dataset["rows"]:
                handle.write(json.dumps(row, sort_keys=True) + "\n")
    elif fmt_normalized == "csv":
        rows = dataset["rows"]
        fieldnames: list[str] = []
        for row in rows:
            for key in row.keys():
                if key not in fieldnames:
                    fieldnames.append(key)
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames or ["research_subject_key"])
            writer.writeheader()
            for row in rows:
                flat = {}
                for key, value in row.items():
                    if isinstance(value, (dict, list)):
                        flat[key] = json.dumps(value, sort_keys=True)
                    else:
                        flat[key] = value
                writer.writerow(flat)
    elif fmt_normalized == "parquet":
        raise ValueError(
            "parquet_not_supported_without_dependency; use csv or jsonl"
        )
    else:
        raise ValueError(f"unsupported_export_format:{fmt}")

    return {
        "path": str(path),
        "format": fmt_normalized,
        "row_count": dataset["row_count"],
        "labeled_row_count": dataset["labeled_row_count"],
        "target": dataset["target"],
        "feature_version": feature_version,
        "privacy_note": dataset["privacy_note"],
    }
