import { useMemo, useState } from "react";
import { authRequest } from "./authApi";

const API_URL = import.meta.env.VITE_API_URL ?? (import.meta.env.DEV ? "" : "http://127.0.0.1:8000");

const CLINICAL_DOMAINS = [
  "cardiology",
  "critical_care",
  "dermatology",
  "diabetes",
  "emergency",
  "endocrinology",
  "gastroenterology",
  "geriatrics",
  "hematology",
  "hepatology",
  "infectious",
  "medication_safety",
  "nephrology",
  "neurology",
  "nutrition",
  "oncology",
  "ophthalmology",
  "orthopedics",
  "pain",
  "pediatrics",
  "pharmacogenomics",
  "preventive",
  "psychiatry",
  "pulmonary",
  "rheumatology",
  "transplant",
  "womens_health",
];

export function fetchKnowledgeSources() {
  return authRequest("/api/knowledge/sources");
}

export function fetchSubstanceIntakeRecords({ importMethod, reviewStatus } = {}) {
  const params = new URLSearchParams();
  if (importMethod) params.set("import_method", importMethod);
  if (reviewStatus) params.set("review_status", reviewStatus);
  const query = params.toString();
  return authRequest(`/api/knowledge/substance-intake${query ? `?${query}` : ""}`);
}

export function fetchSubstanceIntakeDetail(sourceId) {
  return authRequest(`/api/knowledge/substance-intake/${encodeURIComponent(sourceId)}`);
}

export function importSubstanceSourceManual({
  file,
  sourceUrl,
  publisher,
  sourceType,
  title,
  documentIdentifier,
  documentVersion,
  publicationDate,
  expectedHash,
  dryRun = false,
}) {
  const formData = new FormData();
  formData.append("file", file);
  formData.append("source_url", sourceUrl.trim());
  formData.append("publisher", publisher);
  formData.append("source_type", sourceType);
  if (title?.trim()) formData.append("title", title.trim());
  if (documentIdentifier?.trim()) formData.append("document_identifier", documentIdentifier.trim());
  if (documentVersion?.trim()) formData.append("document_version", documentVersion.trim());
  if (publicationDate?.trim()) formData.append("publication_date", publicationDate.trim());
  if (expectedHash?.trim()) formData.append("expected_hash", expectedHash.trim());
  formData.append("dry_run", dryRun ? "true" : "false");

  return authRequest("/api/knowledge/substance-intake/manual", {
    method: "POST",
    body: formData,
  });
}

export const SUBSTANCE_INTAKE_PUBLISHERS = ["CDC", "SAMHSA"];
export const SUBSTANCE_INTAKE_SOURCE_TYPES = [
  { id: "cdc_guideline", label: "CDC opioid prescribing guideline", publisher: "CDC" },
  { id: "cdc_overdose_prevention", label: "CDC overdose prevention guidance", publisher: "CDC" },
  { id: "samhsa_tip", label: "SAMHSA TIP 63 (MOUD)", publisher: "SAMHSA" },
];

export function fetchKnowledgeSourceDetail(sourceId) {
  return authRequest(`/api/knowledge/sources/${encodeURIComponent(sourceId)}`);
}

export function createKnowledgeSource({
  file,
  sourceId,
  title,
  organization,
  clinicalDomain,
  organizationSlug,
  version,
  originalSourceUrl,
  navigationUrl,
}) {
  const formData = new FormData();
  formData.append("file", file);
  formData.append("source_id", sourceId.trim());
  formData.append("title", title.trim());
  formData.append("organization", organization.trim());
  formData.append("clinical_domain", clinicalDomain);
  if (organizationSlug?.trim()) formData.append("organization_slug", organizationSlug.trim());
  if (version?.trim()) formData.append("version", version.trim());
  if (originalSourceUrl?.trim()) formData.append("original_source_url", originalSourceUrl.trim());
  if (navigationUrl?.trim()) formData.append("navigation_url", navigationUrl.trim());

  return authRequest("/api/knowledge/sources", {
    method: "POST",
    body: formData,
  });
}

export function verifyKnowledgeSource(sourceId, payload) {
  return authRequest(`/api/knowledge/sources/${encodeURIComponent(sourceId)}/verify`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function replaceKnowledgeSourcePdf(sourceId, { file, reason, reextractUrl = true }) {
  const formData = new FormData();
  formData.append("file", file);
  if (reason?.trim()) formData.append("reason", reason.trim());
  formData.append("reextract_url", reextractUrl ? "true" : "false");

  return authRequest(`/api/knowledge/sources/${encodeURIComponent(sourceId)}/pdf`, {
    method: "POST",
    body: formData,
  });
}

export function knowledgeSourcePdfUrl(sourceId) {
  return `${API_URL}/api/knowledge/sources/${encodeURIComponent(sourceId)}/pdf`;
}

export function resolveSourceOpenUrl(row) {
  const candidates = [row?.originalSourceUrl, row?.navigationUrl];
  for (const value of candidates) {
    if (typeof value === "string" && /^https?:\/\//i.test(value.trim())) {
      return value.trim();
    }
  }
  return null;
}

export function slugifySourceId(value) {
  return (value || "")
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .slice(0, 80);
}

export { CLINICAL_DOMAINS };
