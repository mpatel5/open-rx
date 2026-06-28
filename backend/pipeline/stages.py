"""Named pipeline stages in execution order."""

EXTRACT = "extract"
NORMALIZE = "normalize"
COST_CATALOG = "cost_catalog"
REPORT = "report"

STAGES = (
    EXTRACT,
    NORMALIZE,
    COST_CATALOG,
    REPORT,
)
