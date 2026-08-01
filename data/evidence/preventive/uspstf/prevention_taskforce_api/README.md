# USPSTF Prevention TaskForce API cache

Authorized Tier 1 JSON cache for USPSTF recommendations.

**Sync:**

```bash
# Add OPENRX_USPSTF_API_KEY to .env (never commit the key)
python scripts/sync_uspstf.py
```

**Compliance:**
- Reproduce USPSTF recommendation text verbatim in the product UI.
- Cite USPSTF / AHRQ with appropriate copyright notice.
- Use local filtering (`filter_recommendations` in `backend/services/evidence/uspstf_api.py`).
- Re-sync only when `meta.json` ETag/Last-Modified indicates an update (or weekly at most).

**Deployment:** every environment that serves medication reviews must run `python scripts/sync_uspstf.py` after setting `OPENRX_USPSTF_API_KEY`. If the cache is missing, clinician views show an operational unavailable notice and patient views omit USPSTF recommendations rather than showing an empty list.

Files written by sync:
- `recommendations.json` — full API payload
- `meta.json` — sync metadata and license pointers
