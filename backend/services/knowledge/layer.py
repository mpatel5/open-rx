"""Consumer-agnostic Knowledge Layer — answers questions, performs no reasoning."""

from __future__ import annotations

import hashlib
from typing import Any

from backend.models.knowledge_record import KnowledgeBundle, KnowledgeRecord
from backend.services.knowledge.query import KnowledgeQuery


class KnowledgeLayer:
    """
    Unified access to authoritative clinical knowledge.

    Responsibilities:
      - fetch and normalize source payloads into immutable KnowledgeRecords
      - answer source-agnostic queries

    Non-responsibilities:
      - patient applicability (Clinical Intelligence)
      - severity / ranking (Policy Engine)
      - knowing which workflow requested data
    """

    def query(self, knowledge_query: KnowledgeQuery) -> KnowledgeBundle:
        records: list[KnowledgeRecord] = []
        aspects = set(knowledge_query.aspects or ("identity",))
        context = knowledge_query.context or {}
        source_filter = set(knowledge_query.source_filter or ())

        if self._allows_source("rxnorm", source_filter):
            records.extend(self._rxnorm_records(knowledge_query, aspects, context))
        if self._allows_source("dailymed", source_filter):
            records.extend(self._dailymed_records(knowledge_query, aspects, context))
        if self._allows_source("guidelines", source_filter):
            records.extend(self._guideline_records(knowledge_query, aspects, context))

        query_id = hashlib.sha256(knowledge_query.query_key().encode()).hexdigest()[:16]
        return KnowledgeBundle(query_id=query_id, records=tuple(records))

    @staticmethod
    def _allows_source(source: str, source_filter: set[str]) -> bool:
        return not source_filter or source in source_filter

    def _subject_text(self, knowledge_query: KnowledgeQuery) -> str:
        if isinstance(knowledge_query.subject, tuple):
            return " + ".join(str(item) for item in knowledge_query.subject)
        return str(knowledge_query.subject)

    def _rxnorm_records(
        self,
        knowledge_query: KnowledgeQuery,
        aspects: set[str],
        context: dict[str, Any],
    ) -> list[KnowledgeRecord]:
        if "identity" not in aspects:
            return []
        subject = self._subject_text(knowledge_query)
        medication = context.get("medication") or {}
        return [
            KnowledgeRecord.create(
                source="rxnorm",
                source_version=str(medication.get("rxcui") or "unknown"),
                record_type="identity",
                content={
                    "subject": subject,
                    "generic_name": medication.get("generic_name"),
                    "rxcui": medication.get("rxcui"),
                    "ingredients": medication.get("related", {}).get("IN", []),
                },
                reference_url="https://rxnav.nlm.nih.gov/",
                citation=medication.get("generic_name") or subject,
            )
        ]

    def _dailymed_records(
        self,
        knowledge_query: KnowledgeQuery,
        aspects: set[str],
        context: dict[str, Any],
    ) -> list[KnowledgeRecord]:
        label_sections = context.get("label_sections") or {}
        if not label_sections:
            return []

        subject = self._subject_text(knowledge_query)
        setid = str(label_sections.get("_setid") or context.get("setid") or "unknown")
        reference_url = label_sections.get("_reference_url") or context.get("reference_url")
        records: list[KnowledgeRecord] = []

        section_map = {
            "contraindications": ("contraindication", "contraindications"),
            "pregnancy": ("pregnancy", "pregnancy"),
            "interactions": ("interaction", "drug_interactions"),
            "renal": ("dose_limit", "dosage_and_administration"),
            "hepatic": ("dose_limit", "dosage_and_administration"),
            "lactation": ("lactation", "lactation"),
        }
        for aspect in aspects:
            mapping = section_map.get(aspect)
            if not mapping:
                continue
            record_type, section_key = mapping
            text = label_sections.get(section_key)
            if not text:
                continue
            records.append(
                KnowledgeRecord.create(
                    source="dailymed",
                    source_version=setid,
                    record_type=record_type,
                    content={
                        "subject": subject,
                        "aspect": aspect,
                        "section": section_key,
                        "text": text,
                    },
                    reference_url=reference_url,
                    citation=f"DailyMed {section_key.replace('_', ' ')}",
                    excerpt=str(text)[:500],
                )
            )
        return records

    def _guideline_records(
        self,
        knowledge_query: KnowledgeQuery,
        aspects: set[str],
        context: dict[str, Any],
    ) -> list[KnowledgeRecord]:
        chunks = context.get("guideline_chunks") or []
        if not chunks:
            return []
        subject = self._subject_text(knowledge_query)
        records: list[KnowledgeRecord] = []
        for index, chunk in enumerate(chunks):
            if not isinstance(chunk, dict):
                continue
            records.append(
                KnowledgeRecord.create(
                    source="guidelines",
                    source_version=str(chunk.get("document_version") or chunk.get("version") or "unknown"),
                    record_type="therapy_recommendation",
                    content={
                        "subject": subject,
                        "aspects": sorted(aspects),
                        "chunk_id": chunk.get("chunk_id") or f"chunk_{index}",
                        "text": chunk.get("text") or chunk.get("content") or "",
                        "organization": chunk.get("organization"),
                        "section": chunk.get("section"),
                    },
                    reference_url=chunk.get("reference_url") or chunk.get("url"),
                    citation=chunk.get("citation") or chunk.get("title"),
                    excerpt=str(chunk.get("text") or chunk.get("content") or "")[:500],
                )
            )
        return records
