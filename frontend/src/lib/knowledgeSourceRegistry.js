import registryData from "../data/knowledgeSources.json" with { type: "json" };
import { inferSourceId } from "./guidelineRegistry.js";

const SOURCES = registryData?.sources || {};

export function knowledgeSource(sourceId) {
  if (!sourceId) return null;
  return SOURCES[sourceId] || null;
}

export function resolveKnowledgeSource(record = {}) {
  const sourceId = record.sourceId || record.source_id || inferSourceId({
    title: record.sourceTitle || record.source_title || record.guideline || record.title || record.source,
    organization: record.organization,
  });
  const source = knowledgeSource(sourceId);
  if (!source) {
    return { ...record, sourceId: sourceId || null };
  }
  return {
    ...source,
    ...record,
    sourceId,
    organization: source.organization || record.organization,
    title: source.guideline || source.title || record.title,
    guideline: source.guideline || record.guideline,
    version: source.version || record.version,
    originalSourceUrl: source.originalSourceUrl || null,
    navigationUrl: source.navigationUrl || null,
    doi: source.doi || null,
    publisher: source.publisher || null,
    publicationDate: source.publicationDate || null,
    localPdf: source.localPdf || null,
    retrievedAt: source.retrievedAt || record.retrievedAt || null,
    snapshotId: (source.snapshotIds && source.snapshotIds[0]) || record.snapshotId || record.knowledgeSnapshotId,
  };
}

export function normalizeEvidenceRecord(record = {}) {
  const out = { ...record };
  delete out.originalSourceUrl;
  delete out.original_source_url;
  delete out.canonicalUrl;
  delete out.canonical_url;
  delete out.navigationUrl;
  delete out.navigation_url;
  const sourceId = out.sourceId || out.source_id || inferSourceId({
    title: out.sourceTitle || out.source_title || out.guideline || out.title || out.source,
    organization: out.organization,
  });
  if (sourceId) {
    out.sourceId = sourceId;
    delete out.source_id;
  }
  return out;
}

export function normalizeSupportingGuideline(guideline = {}) {
  const source = resolveKnowledgeSource(guideline);
  const title = source.guideline || guideline.guidelineDisplay || guideline.guideline || guideline.title || "";
  return {
    ...guideline,
    ...source,
    sourceId: source.sourceId,
    organization: source.organization || guideline.organization,
    title: source.title || title,
    guidelineDisplay: guideline.guidelineDisplay || guideline.guideline || source.guideline || title,
    version: source.version || guideline.version,
    navigationUrl: source.navigationUrl,
    originalSourceUrl: source.originalSourceUrl,
    doi: source.doi,
    publisher: source.publisher,
    publicationDate: source.publicationDate,
    localPdf: source.localPdf,
    retrievedAt: source.retrievedAt || guideline.retrievedAt,
    guidelineConcern: guideline.guidelineConcern || guideline.guideline_concern || guideline.excerpt || "",
    excerpt: guideline.excerpt || guideline.guidelineConcern || guideline.guideline_concern || "",
  };
}
