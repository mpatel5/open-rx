"""Database and cache entry points."""

from backend.db_cache import (  # noqa: F401
    CACHE_DB_PATHS,
    cache_stats,
    db_path_for_source,
    delete_cached,
    get_cached,
    init_cache,
    is_fresh,
    set_cached,
    ttl_seconds_for_source,
)
from backend.dose_rule_db import (  # noqa: F401
    DB_PATH as DOSE_RULE_DB_PATH,
    dose_rule_db_stats,
    ensure_dose_rule_db,
    ensure_rules_for_medications,
    init_dose_rule_db,
    load_dose_documents,
    load_dose_rules,
    seed_dose_rule_db,
)
from backend.reference_db import (  # noqa: F401
    DB_PATH as REFERENCE_DB_PATH,
    clinical_catalog_stats,
    ensure_reference_db,
    load_cpic_rules,
    seed_reference_db,
)
from backend.services.optimization.costplus_loader import (  # noqa: F401
    DB_PATH as COSTPLUS_DB_PATH,
    ensure_costplus_products,
    get_costplus_snapshot_meta,
)
