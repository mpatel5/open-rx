"""Static geriatric safety knowledge — age thresholds, agent keywords, coverage notes."""

from __future__ import annotations

MIN_GERIATRIC_AGE = 65

SEDATING_AGENT_KEYWORDS = (
    "zolpidem",
    "zaleplon",
    "eszopiclone",
    "diphenhydramine",
    "hydroxyzine",
    "promethazine",
    "trazodone",
    "morphine",
    "oxycodone",
    "hydrocodone",
    "codeine",
    "alprazolam",
    "lorazepam",
    "diazepam",
    "clonazepam",
    "gabapentin",
    "pregabalin",
    "cyclobenzaprine",
    "amitriptyline",
    "nortriptyline",
    "doxepin",
)

GERIATRIC_COVERAGE_NOTE = (
    "Geriatric safety applies when patient age is ≥65. Rules use curated Beers, "
    "STOPP/START, burden, frailty catalogs and FDA geriatric label sections."
)
