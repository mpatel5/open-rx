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
