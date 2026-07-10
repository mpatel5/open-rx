"""Role-specific note renderers over the canonical note context.

Same clinical intelligence, different emphasis:
  - Pharmacist SOAP → Drug Therapy Problems, medication optimization, monitoring
  - Physician SOAP  → assessment by disease, treatment plan
  - Patient Education → plain language, questions to ask, what changed

Missing/conflicting data is surfaced honestly in every renderer.
"""

from __future__ import annotations

from backend.services.documentation.note_context import build_note_context


def _confidence_footer(context: dict) -> list[str]:
    dc = context.get("data_completeness") or {}
    if not dc:
        return []
    pct = dc.get("completeness_pct")
    conf = dc.get("confidence_level")
    rel = dc.get("reliability")
    bits = []
    if pct is not None:
        bits.append(f"data completeness {pct:g}%")
    if conf:
        bits.append(f"assessment confidence {str(conf).title()}")
    if rel:
        bits.append(f"recommendation reliability {str(rel).title()}")
    if not bits:
        return []
    return ["", "— Note reliability: " + "; ".join(bits) + " —"]


def _objective_block(context: dict, *, med_first: bool) -> list[str]:
    obj = context["objective"]
    lines: list[str] = []
    meds = obj.get("medications") or []
    labs = obj.get("documented_labs") or []
    unavailable = obj.get("unavailable_labs") or []

    def med_lines():
        out = ["Medications:"]
        out += [f"  - {m}" for m in meds] or ["  - None documented"]
        return out

    def lab_lines():
        out = []
        for lab in labs:
            out.append(f"  {lab['label']}: {lab['value']}")
        for lab in unavailable:
            out.append(f"  {lab}: unavailable")
        return out or ["  No labs documented"]

    if med_first:
        lines += med_lines()
        lines.append("Labs:")
        lines += lab_lines()
    else:
        lines += lab_lines()
        lines += med_lines()
    return lines


def render_pharmacist_soap(context: dict) -> str:
    s = context["subjective"]
    lines = ["PHARMACIST SOAP NOTE", "=" * 20, ""]

    lines.append("S — Subjective")
    if s.get("header"):
        lines.append(f"  {s['header']}.")
    for item in s.get("reported") or []:
        lines.append(f"  {item}")
    if not s.get("reported"):
        lines.append("  No subjective medication concerns documented.")
    lines.append("")

    lines.append("O — Objective")
    lines += ["  " + ln for ln in _objective_block(context, med_first=True)]
    lines.append("")

    lines.append("A — Assessment (Drug Therapy Problems)")
    dtps = context["drug_therapy_problems"]
    if not dtps:
        lines.append("  No drug therapy problems identified.")
    for i, dtp in enumerate(dtps, 1):
        med = dtp.get("medication")
        head = f"  Drug Therapy Problem #{i}"
        lines.append(head)
        label = f"    {med}: " if med else "    "
        lines.append(f"{label}{dtp.get('problem')}")
        if dtp.get("limitation"):
            lines.append(f"    Assessment limitation: {dtp['limitation']}")
    lines.append("")

    lines.append("P — Plan")
    plan = context["plan"]
    for change in plan.get("changes") or []:
        lines.append(f"  - {change}")
    for mon in plan.get("monitoring") or []:
        lines.append(f"  - {mon}")
    for gap in plan.get("data_gathering") or []:
        lines.append(f"  - {gap}")
    if not any(plan.values()):
        lines.append("  Continue current regimen; no changes indicated.")

    lines += _confidence_footer(context)
    return "\n".join(lines).rstrip() + "\n"


def render_physician_soap(context: dict) -> str:
    s = context["subjective"]
    lines = ["PHYSICIAN SOAP NOTE", "=" * 19, ""]

    lines.append("S — Subjective")
    if s.get("header"):
        lines.append(f"  {s['header']} presents for follow-up.")
    for cond in s.get("conditions") or []:
        lines.append(f"  History of {cond}.")
    for item in s.get("reported") or []:
        lines.append(f"  {item}")
    lines.append("")

    lines.append("O — Objective")
    lines += ["  " + ln for ln in _objective_block(context, med_first=False)]
    lines.append("")

    lines.append("A — Assessment")
    assessments = context["assessment_by_disease"]
    if not assessments:
        lines.append("  See medication assessment.")
    for i, a in enumerate(assessments, 1):
        lines.append(f"  {i}. {a['condition']}")
        for note in a.get("notes") or []:
            if note:
                lines.append(f"     - {note}")
    lines.append("")

    lines.append("P — Plan")
    plan = context["plan"]
    for change in plan.get("changes") or []:
        lines.append(f"  - {change}")
    for mon in plan.get("monitoring") or []:
        lines.append(f"  - {mon}")
    for gap in plan.get("data_gathering") or []:
        lines.append(f"  - {gap}")
    if not any(plan.values()):
        lines.append("  Continue current management.")

    lines += _confidence_footer(context)
    return "\n".join(lines).rstrip() + "\n"


def render_patient_education(context: dict) -> str:
    lines = ["YOUR MEDICATION SUMMARY", "=" * 23, ""]

    plan = context["plan"]
    changes = plan.get("changes") or []
    lines.append("What we're changing")
    if changes:
        for change in changes:
            lines.append(f"  • {change}")
    else:
        lines.append("  • No changes to your medications right now.")
    lines.append("")

    monitoring = (plan.get("monitoring") or []) + (plan.get("data_gathering") or [])
    if monitoring:
        lines.append("Tests and monitoring")
        for m in monitoring:
            lines.append(f"  • {m}")
        lines.append("")

    lines.append("Questions to ask your care team")
    dtps = context["drug_therapy_problems"]
    if dtps:
        for dtp in dtps[:5]:
            med = dtp.get("medication")
            if med:
                lines.append(f"  • Is {med} still right for me?")
        lines.append("  • Are any of my medications missing a recent lab check?")
    else:
        lines.append("  • Is my current medication list still right for me?")
    lines.append("")

    dc = context.get("data_completeness") or {}
    if dc.get("missing"):
        lines.append("Note: some information was missing from your record, so a few")
        lines.append("recommendations could not be fully checked. Your care team may")
        lines.append("ask for lab work or details before making changes.")

    return "\n".join(lines).rstrip() + "\n"


NOTE_RENDERERS = {
    "pharmacist-soap": render_pharmacist_soap,
    "physician-soap": render_physician_soap,
    "patient-education": render_patient_education,
}


def render_note(pipeline_result: dict, note_type: str) -> str:
    renderer = NOTE_RENDERERS.get(note_type)
    if renderer is None:
        valid = ", ".join(sorted(NOTE_RENDERERS))
        raise ValueError(f"Unknown note type {note_type!r}. Valid: {valid}")
    context = build_note_context(pipeline_result)
    return renderer(context)
