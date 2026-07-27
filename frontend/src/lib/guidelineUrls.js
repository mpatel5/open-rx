/** @deprecated Import from guidelineRegistry.js — navigation is registry-based, not evidence metadata. */
import {
  guidelineNavigationUrl,
  normalizeEvidenceProvenance,
} from "./guidelineRegistry.js";

export {
  AGS_BEERS_ORIGINAL_PUBLICATION_URL,
  GUIDELINE_REGISTRY,
  guidelineNavigationUrl,
  inferSourceId,
  normalizeEvidenceProvenance,
  normalizeSupportingGuideline,
} from "./guidelineRegistry.js";

export const AGS_BEERS_CRITERIA_URL =
  "https://geriatricscareonline.org/toc/american-geriatrics-society-updated-beers-criteria/CL001";

export function lookupGuidelineUrl({ label = "", organization = "" } = {}) {
  return guidelineNavigationUrl({ title: label, organization });
}

export function resolveGuidelineUrl(_url, contextLabel = "", organization = "") {
  return guidelineNavigationUrl({ title: contextLabel, organization });
}

export function defaultOriginalSourceUrl(guideline) {
  const provenance = normalizeEvidenceProvenance(guideline);
  return provenance.originalSourceUrl || null;
}
