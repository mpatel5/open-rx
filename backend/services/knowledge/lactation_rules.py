"""Static lactation guidance knowledge — markers, sources, and clinical boundaries.

No patient logic. No finding emission.
"""

from __future__ import annotations

LACTATION_SECTIONS = ("lactation", "warnings", "specific_populations")

LACTATION_RISK_MARKERS = (
    "contraindicated during breastfeeding",
    "contraindicated in nursing",
    "not recommended during breastfeeding",
    "not recommended in nursing",
    "avoid breastfeeding",
    "avoid use during breastfeeding",
    "discontinue breastfeeding",
    "should not be used during breastfeeding",
    "excreted into human milk",
    "present in human milk",
    "detected in human milk",
    "potential for serious adverse reactions in nursing infants",
)

LACTATION_CAUTION_MARKERS = (
    "caution should be exercised",
    "use caution",
    "monitor the infant",
    "consider alternative",
    "unknown if excreted",
    "limited data",
    "insufficient data",
)

SOURCE_PRIORITY = {
    "lactmed_record": 4,
    "mothertobaby_record": 3,
    "label_lactation": 2,
    "guideline_rag": 1,
}

REVIEW_MARKERS = (
    "limited data",
    "insufficient data",
    "unknown if",
    "not known",
    "uncertain",
    "not established",
)

# Relative infant dose interpretation bands (LactMed convention).
RID_MONITOR_THRESHOLD_PERCENT = 10.0

MISSING_BREASTFEEDING_NOTE = (
    "Lactation safety checks apply when breastfeeding is documented on the patient profile."
)

COVERAGE_NOTE = (
    "Lactation safety evaluated via guideline RAG, LactMed®, MotherToBaby, "
    "and FDA DailyMed lactation sections — no curated lactation catalog."
)

MEDICATION_PROHIBITED_TOKENS = ("do not use", "contraindicated", "avoid use of")

BREASTFEEDING_CONTEXT_TOKENS = (
    "breastfeed",
    "breast milk",
    "nursing",
    "human milk",
    "lactation",
)
