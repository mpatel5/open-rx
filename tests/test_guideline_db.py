"""Guideline database seed and load checks."""

from backend.guideline_db import (
    guideline_db_stats,
    load_guideline_documents,
    load_guideline_rules,
    seed_guideline_db,
)


def test_guideline_db_seed_and_load():
    seed_guideline_db(force=True)
    stats = guideline_db_stats()

    assert stats["document_count"] >= 12
    assert stats["rule_count"] >= 21
    assert stats["documents_with_pdf"] >= 1

    documents = load_guideline_documents()
    rules = load_guideline_rules()

    assert len(documents) == stats["document_count"]
    assert len(rules) == stats["rule_count"]
    assert all(rule.get("reference_url") for rule in rules)
    assert all(rule.get("document_id") for rule in rules)


if __name__ == "__main__":
    test_guideline_db_seed_and_load()
    print("guideline DB checks passed.")
