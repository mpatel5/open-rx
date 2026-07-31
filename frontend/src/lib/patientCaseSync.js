import {
  deletePatientReview,
  listPatientReviews,
  upsertPatientReview,
} from "../api";
import {
  deletePatientCase,
  loadPatientCases,
  replacePatientCases,
  upsertPatientCase,
} from "./patientCases";

export function patientReviewsUseServer(session) {
  return Boolean(session?.sessionToken);
}

export async function loadPatientReviewsForSession(session) {
  if (!patientReviewsUseServer(session)) {
    return loadPatientCases();
  }

  const remoteResult = await listPatientReviews();
  const remote = Array.isArray(remoteResult?.reviews) ? remoteResult.reviews : [];
  const remoteIds = new Set(remote.map((item) => item.id));
  let merged = [...remote];

  const local = loadPatientCases();
  for (const entry of local) {
    if (remoteIds.has(entry.id)) continue;
    try {
      const uploaded = await upsertPatientReview(entry.id, entry);
      merged = Array.isArray(uploaded?.reviews) ? uploaded.reviews : merged;
      remoteIds.add(entry.id);
    } catch {
      merged = [entry, ...merged.filter((item) => item.id !== entry.id)];
    }
  }

  replacePatientCases(merged);
  return merged;
}

export async function savePatientReviewForSession(session, entry) {
  if (patientReviewsUseServer(session)) {
    const result = await upsertPatientReview(entry.id, entry);
    const cases = Array.isArray(result?.reviews) ? result.reviews : [];
    replacePatientCases(cases);
    return { cases, saved: true, entry };
  }

  const { cases, saved } = upsertPatientCase(entry);
  if (saved) replacePatientCases(cases);
  return { cases, saved, entry: saved ? entry : null };
}

export async function deletePatientReviewForSession(session, id) {
  if (patientReviewsUseServer(session)) {
    const result = await deletePatientReview(id);
    const cases = Array.isArray(result?.reviews) ? result.reviews : [];
    replacePatientCases(cases);
    return cases;
  }
  const cases = deletePatientCase(id);
  return cases;
}
