"""Clinical reasoning chains — expose how OpenRx reached a recommendation."""

from __future__ import annotations


def _egfr(patient: dict | None) -> float | None:
    labs = (patient or {}).get("labs") or {}
    value = labs.get("egfr")
    return float(value) if value is not None else None


def _potassium(patient: dict | None) -> float | None:
    labs = (patient or {}).get("labs") or {}
    value = labs.get("potassium")
    return float(value) if value is not None else None


def _conditions_blob(patient: dict | None) -> str:
    return " ".join(str(c).lower() for c in (patient or {}).get("conditions") or [])


def _format_chain(steps: list[str]) -> str:
    if not steps:
        return ""
    lines = [steps[0]]
    for step in steps[1:]:
        lines.extend([" ↓", step])
    return "\n".join(lines)


def build_reasoning_chain(
    *,
    generic: str,
    action: str,
    patient: dict | None = None,
    target_dose: str | None = None,
    reason: str | None = None,
) -> dict:
    """Build a structured reasoning chain for a regimen recommendation."""
    token = (generic or "").lower().split()[0]
    action_l = (action or "").lower()
    steps: list[str] = ["Patient"]
    chain_type = "clinical_pathway"

    if token == "metformin" and action_l in {"reduce", "stop"}:
        egfr = _egfr(patient)
        if "ckd" in _conditions_blob(patient) or (egfr is not None and egfr < 60):
            steps.append("CKD")
        if egfr is not None:
            steps.append(f"eGFR {egfr:g}")
        steps.extend(["FDA renal dosing", f"{action} metformin"])
        if target_dose:
            steps.append(target_dose)
        chain_type = "renal_dose_adjustment"

    elif token == "spironolactone" and action_l in {"temporarily hold", "hold", "reduce"}:
        potassium = _potassium(patient)
        if potassium is not None and potassium >= 5.0:
            steps.extend([f"Potassium {potassium:g}", "Hyperkalemia risk", f"{action.title()} spironolactone"])
        else:
            steps.extend(["RAAS combination", "Hyperkalemia risk", f"{action.title()} spironolactone"])
        if target_dose:
            steps.append(target_dose)
        chain_type = "electrolyte_safety"

    elif token == "ibuprofen" and action_l in {"replace", "stop"}:
        steps.extend(["Anticoagulation", "NSAID bleeding risk", "Avoid ibuprofen", "Acetaminophen if needed"])
        chain_type = "bleeding_prevention"

    elif token == "simvastatin" and action_l == "stop":
        steps.extend(["Duplicate statin therapy", "Myopathy risk", "Stop simvastatin", "Continue single statin"])
        chain_type = "duplicate_therapy"

    elif token in {"empagliflozin", "dapagliflozin", "canagliflozin"} and action_l == "add":
        steps.extend(["Diabetic kidney disease", "ADA/KDIGO", "Add SGLT2 inhibitor", token.title()])
        chain_type = "guideline_optimization"

    elif token == "glipizide" and action_l in {"replace", "switch", "stop"}:
        steps.extend(["CKD + hypoglycemia risk", "ADA/KDIGO", "Replace sulfonylurea", "SGLT2 inhibitor"])
        chain_type = "guideline_optimization"

    elif token == "aspirin" and "confirm" in action_l:
        steps.extend(["Atrial fibrillation + anticoagulation", "Bleeding risk", "Confirm aspirin indication"])
        chain_type = "bleeding_prevention"

    elif token == "allopurinol" and action_l == "reduce":
        egfr = _egfr(patient)
        if egfr is not None:
            steps.extend([f"eGFR {egfr:g}", "CKD dose adjustment", "Reduce allopurinol"])
        if target_dose:
            steps.append(target_dose)
        chain_type = "renal_dose_adjustment"

    else:
        if reason:
            steps.append(reason[:80])
        steps.append(f"{action} {generic.title()}")
        if target_dose:
            steps.append(target_dose)

    return {
        "steps": steps,
        "graph": _format_chain(steps),
        "chain_type": chain_type,
    }


def format_reasoning_chain_text(chain: dict | None) -> list[str]:
    if not chain or not chain.get("graph"):
        return []
    return [
        "Clinical reasoning",
        chain["graph"],
        "",
    ]


def _append_unique(steps: list[str], value: str) -> None:
    if value and value not in steps:
        steps.append(value)


def _format_branch_tree(hub: str, paths: list[list[str]]) -> list[str]:
    lines = [hub]
    for index, path in enumerate(paths):
        if not path:
            continue
        branch = "├─" if index < len(paths) - 1 else "└─"
        lines.append(f" {branch} {path[0]}")
        prefix = " │  " if index < len(paths) - 1 else "    "
        for step in path[1:]:
            lines.append(f"{prefix}↓")
            lines.append(f"{prefix}{step}")
    return lines


def build_global_reasoning_graph(
    regimen_plan: list[dict] | None,
    *,
    patient: dict | None = None,
) -> dict:
    """Connect regimen recommendations into a branching patient-level knowledge graph."""
    plan = regimen_plan or []
    egfr = _egfr(patient)
    potassium = _potassium(patient)
    conditions = _conditions_blob(patient)
    branches: list[dict] = []
    edges: list[dict] = []

    ckd_paths: list[list[str]] = []
    if "ckd" in conditions or (egfr is not None and egfr < 60):
        hub = f"CKD (eGFR {egfr:g})" if egfr is not None else "CKD"
        if any(
            (row.get("medication") or "").lower().startswith("metformin")
            and (row.get("action") or "").lower() in {"reduce", "stop"}
            for row in plan
        ):
            target = next(
                (
                    row.get("target_dose") or row.get("dose_change")
                    for row in plan
                    if (row.get("medication") or "").lower().startswith("metformin")
                ),
                None,
            )
            path = ["Metformin", "Lactic acidosis risk", "Dose reduction"]
            if target:
                path.append(str(target))
            path.append("HbA1c follow-up")
            ckd_paths.append(path)
        if any(
            (row.get("medication") or "").lower().startswith("allopurinol")
            and (row.get("action") or "").lower() == "reduce"
            for row in plan
        ):
            ckd_paths.append(["Allopurinol", "CKD dose adjustment"])
        if any(
            (row.get("medication") or "").lower().startswith(("lisinopril", "enalapril", "ramipril"))
            for row in plan
        ):
            ckd_paths.append(["ACE inhibitor", "Monitor potassium & renal function"])
        if ckd_paths:
            branches.append({"hub": hub, "paths": ckd_paths})

    electrolyte_paths: list[list[str]] = []
    if potassium is not None and potassium >= 5.0:
        if any((row.get("medication") or "").lower().startswith("spironolactone") for row in plan):
            electrolyte_paths.append([
                "Spironolactone",
                "Hyperkalemia risk",
                "Hold or reduce dose",
            ])
        if any((row.get("medication") or "").lower().startswith(("lisinopril", "enalapril")) for row in plan):
            electrolyte_paths.append(["RAAS blockade", "Potassium monitoring"])
        if electrolyte_paths:
            branches.append({"hub": f"Potassium {potassium:g}", "paths": electrolyte_paths})

    bleeding_paths: list[list[str]] = []
    if any((row.get("medication") or "").lower().startswith("ibuprofen") for row in plan):
        bleeding_paths.append(["Ibuprofen", "Bleeding risk", "Avoid / replace"])
    if any(
        (row.get("medication") or "").lower().startswith("aspirin")
        and "confirm" in (row.get("action") or "").lower()
        for row in plan
    ):
        bleeding_paths.append(["Aspirin + anticoagulation", "Confirm indication"])
    if bleeding_paths:
        branches.append({"hub": "Anticoagulation", "paths": bleeding_paths})

    if any(
        (row.get("medication") or "").lower().startswith(("empagliflozin", "dapagliflozin"))
        and (row.get("action") or "").lower() == "add"
        for row in plan
    ):
        branches.append({
            "hub": "Diabetic kidney disease",
            "paths": [["ADA/KDIGO", "Add SGLT2 inhibitor", "Cardiorenal benefit"]],
        })

    graph_lines = ["Patient"]
    for index, branch in enumerate(branches):
        connector = "├─" if index < len(branches) - 1 else "└─"
        graph_lines.append(f" {connector} {branch['hub']}")
        prefix = " │  " if index < len(branches) - 1 else "    "
        for path_index, path in enumerate(branch["paths"]):
            path_branch = "├─" if path_index < len(branch["paths"]) - 1 else "└─"
            graph_lines.append(f"{prefix}{path_branch} {' → '.join(path)}")
            for step_index in range(len(path) - 1):
                edges.append({"from": path[step_index], "to": path[step_index + 1]})

    graph = "\n".join(graph_lines) if len(graph_lines) > 1 else ""
    steps = ["Patient"] + [branch["hub"] for branch in branches]

    return {
        "steps": steps,
        "edges": edges,
        "branches": branches,
        "graph": graph,
        "node_count": len(steps),
    }


def format_global_reasoning_graph_text(graph: dict | None) -> list[str]:
    if not graph or not graph.get("graph"):
        return []
    return [
        "Clinical Knowledge Graph",
        "========================",
        "",
        graph["graph"],
        "",
    ]
