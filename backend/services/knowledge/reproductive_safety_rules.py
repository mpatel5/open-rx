"""Static reproductive safety knowledge — markers, sources, and ownership boundaries."""

from __future__ import annotations

PREGNANCY_LABEL_MARKERS = (
    "pregnan",
    "teratogen",
    "fetal",
    "embryo",
    "birth defect",
    "abortifacient",
    "reproductive potential",
)

MEDLINEPLUS_PREGNANCY_CUES = (
    "pregnan",
    "fetal",
    "fetus",
    "birth defect",
    "teratogen",
    "trimester",
    "embryo",
    "miscarriage",
    "congenital",
    "kernicterus",
    "avoid if you are pregnant",
    "do not take if you are pregnant",
    "talk to your doctor if you are pregnant",
    "talk to your healthcare provider if you are pregnant",
    "tell your doctor if you are pregnant",
    "before taking this medicine if you are pregnant",
)

DISPLAY_SOURCE_PRIORITY = (
    "mothertobaby",
    "dailymed",
    "medlineplus",
)

HIGH_SEVERITY_PHRASES = (
    "contraindicated",
    "should not be used during pregnancy",
    "avoid use during pregnancy",
    "do not use during pregnancy",
    "do not take if you are pregnant",
    "do not take if pregnant",
    "not recommended in pregnancy",
    "not recommended during pregnancy",
    "abortifacient",
    "teratogen",
    "kernicterus",
    "fetal death",
    "fetal toxicity",
    "amniotic fluid",
    "may harm the fetus",
)

MODERATE_SEVERITY_PHRASES = (
    "birth defects",
    "miscarriage",
    "serious adverse",
    "withdrawal",
    "monitor",
    "verify pregnancy",
    "embryofetal",
    "embryo-fetal",
    "congenital malformation",
    "after the first trimester",
)

MISSING_PREGNANCY_SAFETY_NOTE = (
    "Pregnancy safety checks apply when pregnancy is documented on the patient profile."
)

REPRODUCTIVE_SAFETY_COVERAGE_NOTE = (
    "Pregnancy safety evaluated via DailyMed, MotherToBaby, and/or "
    "MedlinePlus (any one source can fire; patient-facing copy prefers "
    "the strongest contraindication-style language among available "
    "excerpts; multiple hits attach as evidence)."
)
