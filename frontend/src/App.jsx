import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import "./App.css";
import "./styles/patient-polish.css";
import Landing from "./screens/Landing";
import OpenRxMark from "./components/OpenRxMark";
import {
  ClinicianForgotPassword,
  ClinicianLogin,
  ClinicianRegister,
  ClinicianResetPassword,
  ClinicianVerifyEmail,
} from "./screens/ClinicianAuth";
import {
  PatientAuthHub,
  PatientForgotPassword,
  PatientLogin,
  PatientRegister,
} from "./screens/PatientAuth";
import {
  clinicianLogout,
  clinicianMe,
  completeClinicianSubmission,
  decideClinicianSubmission,
  fetchClinicianSubmission,
  fetchClinicianSubmissionMessages,
  fetchClinicianSubmissionInbox,
  markClinicianSubmissionViewed,
  deleteClinicianInboxSubmission,
  sendClinicianSubmissionMessage,
  downloadClinicianCompletionPdf,
  analyzeManual,
  patientLogout,
  setClinicianAuthToken,
  setPatientAuthToken,
  getPatientAuthToken,
  patientMe,
} from "./api";
import { formatClinicianDisplayName } from "./lib/clinicianDisplay";
import { intakePayloadFromProfile } from "./lib/clinicianIntake";
import {
  buildClinicianCase,
  deleteClinicianCase,
  ensureDemoCasesInRegistry,
  loadClinicianCases,
  loadClinicianRegistry,
  saveClinicianRegistry,
  upsertClinicianCase,
} from "./lib/clinicianCases";
import {
  normalizeClinicianAnalysis,
  prepareClinicianReviewRegistration,
} from "./lib/clinicianReview";
import {
  buildCaseEntryFromReview,
  dashboardWorkflowCounts,
  getPatient,
  getReview,
  listReviewsForPatient,
  listSavedReviewEntries,
  mergeRegistryPatientNames,
  PATIENT_STATUS,
  repairRegistryPatientLinks,
  REVIEW_STATUS,
  WORKFLOW_BUCKET,
} from "./lib/clinicianRegistry";
import {
  blockReviewDrafting,
  isReviewDraftingBlocked,
  loadAuditEventsFromServer,
  persistCaseSave,
  persistCompletedReview,
  persistDraftUpdate,
  persistFollowUpReview,
  persistPatientArchive,
  persistPatientDelete,
  persistPatientMerge,
  persistPatientRestore,
  persistStartDraftReview,
  tryLoadRegistryHybrid,
  unblockReviewDrafting,
} from "./lib/clinicianRegistryStore";
import {
  listDraftIntakesFromRegistry,
  loadPatientPanelRows,
} from "./lib/clinicianRegistryPanel";
import {
  clinicianReportRowsFromCases,
} from "./lib/clinicianPatientPanel";
import {
  CLINICIAN_REVIEW_NAV_ITEMS,
  isClinicianReviewScreen,
  reviewNavActiveIdForScreen,
} from "./lib/clinicianNav";
import { ClinicianReviewNavProvider } from "./components/clinical/ClinicianReviewNavContext";
import ClinicianReviewShell from "./components/clinical/ClinicianReviewShell";
import {
  loadClinicianWorkspace,
  markInboxRead,
  recordFindingDisposition,
  removeInboxItem,
  removeInboxItemsForCases,
  saveClinicianWorkspace,
  updateSettings,
  updateTaskStatus,
} from "./lib/clinicianWorkspace";
import { buildSparcDemoCase, SPARC_DEMO_CASE_ID } from "./lib/sparcDemoCase";
import {
  buildPatientCase,
  isPatientCaseOpenable,
  loadPatientCases,
} from "./lib/patientCases";
import {
  deletePatientReviewForSession,
  loadPatientReviewsForSession,
  savePatientReviewForSession,
} from "./lib/patientCaseSync";
import {
  clearPatientSession,
  savePatientSession,
} from "./lib/patientSession";

const StartReview = lazy(() => import("./screens/StartReview"));
const Intake = lazy(() => import("./screens/Intake"));
const ClinicianReport = lazy(() => import("./screens/ClinicianReport"));
const ClinicalMissionControl = lazy(() => import("./screens/ClinicalMissionControl"));
const ClinicianHome = lazy(() => import("./screens/ClinicianHome"));
const ClinicianPatients = lazy(() => import("./screens/ClinicianPatients"));
const ClinicianPatientDetail = lazy(() => import("./screens/ClinicianPatientDetail"));
const ClinicianInbox = lazy(() => import("./screens/ClinicianInbox"));
const ClinicianReports = lazy(() => import("./screens/ClinicianReports"));
const ClinicianAnalytics = lazy(() => import("./screens/ClinicianAnalytics"));
const ClinicianSettings = lazy(() => import("./screens/ClinicianSettings"));
const ClinicianTasks = lazy(() => import("./screens/ClinicianTasks"));
const ClinicianGuidelines = lazy(() => import("./screens/ClinicianGuidelines"));
const PatientReport = lazy(() => import("./screens/PatientReport"));
const NoteBuilder = lazy(() => import("./screens/NoteBuilder"));
const ProviderHome = lazy(() => import("./screens/ProviderHome"));
const PatientHome = lazy(() => import("./screens/PatientHome"));

const RECENTS_KEY = "openrx.recent_reviews";
const PROVIDER_KEY = "openrx.provider_session";

function loadRecents() {
  try {
    return JSON.parse(localStorage.getItem(RECENTS_KEY)) || [];
  } catch {
    return [];
  }
}

function saveRecent(entry) {
  try {
    const recents = [entry, ...loadRecents().filter((r) => r.id !== entry.id)].slice(0, 5);
    localStorage.setItem(RECENTS_KEY, JSON.stringify(recents));
    return recents;
  } catch {
    try {
      const slim = [{ ...entry, report: null }, ...loadRecents().map((r) => ({ ...r, report: null }))].slice(0, 5);
      localStorage.setItem(RECENTS_KEY, JSON.stringify(slim));
    } catch {
      return loadRecents();
    }
  }
}

function readAuthDeepLink() {
  const params = new URLSearchParams(window.location.search);
  const token = params.get("token");
  const auth = params.get("auth");
  if (!token || !auth) return null;
  return { token, auth };
}

function clearAuthDeepLink() {
  const url = new URL(window.location.href);
  url.searchParams.delete("token");
  url.searchParams.delete("auth");
  window.history.replaceState({}, "", url.pathname + url.search + url.hash);
}

function persistProvider(session) {
  try {
    localStorage.setItem(PROVIDER_KEY, JSON.stringify(session));
  } catch {
    // ignore quota
  }
}

function clearProviderSession() {
  setClinicianAuthToken(null);
  try {
    localStorage.removeItem(PROVIDER_KEY);
  } catch {
    // ignore
  }
}

function ScreenFallback() {
  return (
    <p className="intake-loading" role="status" aria-live="polite">
      <span className="intake-loading-dot" aria-hidden="true" />
      Loading…
    </p>
  );
}

function App() {
  const [role, setRole] = useState(null);
  const [screen, setScreen] = useState("landing");
  const [patientHomeKey, setPatientHomeKey] = useState(0);
  const [providerHomeKey, setProviderHomeKey] = useState(0);
  const [report, setReport] = useState(null);
  const [recents, setRecents] = useState(loadRecents);
  const [provider, setProvider] = useState(null);
  const [patientSession, setPatientSession] = useState(null);
  const [noteReturn, setNoteReturn] = useState("clinical-mission-control");
  const [authToken, setAuthToken] = useState(null);
  const [authDeepLink, setAuthDeepLink] = useState(() => readAuthDeepLink());
  const [authReturnScreen, setAuthReturnScreen] = useState("patient-home");
  const [patientHomeReturnScreen, setPatientHomeReturnScreen] = useState("patient-auth");
  const [rerunningAnalysis, setRerunningAnalysis] = useState(false);
  const [intakeProfile, setIntakeProfile] = useState(null);
  const [providerInitialCase, setProviderInitialCase] = useState(null);
  const [providerWorkspace, setProviderWorkspace] = useState(null);
  const [activeDraftId, setActiveDraftId] = useState(null);
  const [clinicianRegistry, setClinicianRegistry] = useState(loadClinicianRegistry);
  const [clinicianCases, setClinicianCases] = useState(loadClinicianCases);
  const [clinicianSavingCase, setClinicianSavingCase] = useState(false);
  const [workflowBucketFilter, setWorkflowBucketFilter] = useState(WORKFLOW_BUCKET.NEEDS_CLINICIAN_REVIEW);
  const [workflowCounts, setWorkflowCounts] = useState({});
  const [registryOffline, setRegistryOffline] = useState(false);
  const [activePatientId, setActivePatientId] = useState(null);
  const [clinicianWorkspace, setClinicianWorkspace] = useState(() => loadClinicianWorkspace(null));
  const [patientInitialCase, setPatientInitialCase] = useState(null);
  const [pendingPatientSave, setPendingPatientSave] = useState(null);
  const [patientCases, setPatientCases] = useState(() => loadPatientCases());
  const [clinicianSubmissions, setClinicianSubmissions] = useState([]);
  const [clinicianSubmissionsLoading, setClinicianSubmissionsLoading] = useState(false);
  const [clinicianSubmissionsError, setClinicianSubmissionsError] = useState(null);

  function clearGuestPatientWorkflow({ remountPatientHome = false } = {}) {
    setReport(null);
    setIntakeProfile(null);
    setPatientInitialCase(null);
    if (remountPatientHome) {
      setPatientHomeKey((key) => key + 1);
    }
  }

  useEffect(() => {
    if (!authDeepLink) return;
    setRole("clinician");
    if (authDeepLink.auth === "verify") {
      setScreen("clinician-verify-email");
    } else if (authDeepLink.auth === "reset") {
      setScreen("clinician-reset-password");
    }
    clearAuthDeepLink();
  }, [authDeepLink]);

  useEffect(() => {
    if (role !== "clinician" || !authToken || !provider?.verified) return;
    let cancelled = false;
    clinicianMe()
      .then((result) => {
        if (cancelled) return;
        setProvider(result.provider);
        persistProvider(result.provider);
      })
      .catch(() => {
        if (cancelled) return;
        setProvider(null);
        setAuthToken(null);
        clearProviderSession();
        if (role === "clinician") setScreen("clinician-login");
      });
    return () => {
      cancelled = true;
    };
  }, [authToken, provider?.verified, role]);

  useEffect(() => {
    if (!provider?.verified || !provider?.email) return;
    const workspace = loadClinicianWorkspace(provider.email);
    setClinicianWorkspace(workspace);
    let cancelled = false;
    (async () => {
      let registry = loadClinicianRegistry();
      registry = ensureDemoCasesInRegistry(registry, workspace.settings);
      registry = saveClinicianRegistry(registry);
      const loaded = await tryLoadRegistryHybrid(registry, {
        includeDemo: workspace.settings?.showDemoPatient === true,
        includeArchived: true,
      });
      if (cancelled) return;
      setRegistryOffline(Boolean(loaded.offline));
      const merged = loaded.offline
        ? registry
        : mergeRegistryPatientNames(loaded.registry, registry);
      const repaired = repairRegistryPatientLinks(merged);
      setClinicianRegistry(repaired);
      saveClinicianRegistry(repaired);
      setWorkflowCounts(loaded.workflowCounts || dashboardWorkflowCounts(repaired, { includeDemo: true }));
      setClinicianCases(listSavedReviewEntries(repaired, { includeDemo: workspace.settings?.showDemoPatient === true }));
    })();
    return () => {
      cancelled = true;
    };
  }, [provider?.email, provider?.verified]);

  useEffect(() => {
    if (!provider?.verified || !authToken) return;
    let cancelled = false;
    setClinicianSubmissionsLoading(true);
    setClinicianSubmissionsError(null);
    fetchClinicianSubmissionInbox()
      .then((result) => {
        if (!cancelled) {
          setClinicianSubmissions(Array.isArray(result?.submissions) ? result.submissions : []);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setClinicianSubmissionsError(err?.message || "Could not load the clinician Inbox.");
        }
      })
      .finally(() => {
        if (!cancelled) setClinicianSubmissionsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [provider?.verified, authToken]);

  function listOpenCaseEntriesFromRegistry(registry, settings = {}) {
    return loadClinicianCasesFromRegistry(registry, settings);
  }

  function loadClinicianCasesFromRegistry(registry, settings = {}) {
    return listSavedReviewEntries(repairRegistryPatientLinks(registry), {
      includeDemo: settings?.showDemoPatient === true,
    });
  }

  const showDemoPatients = clinicianWorkspace.settings?.showDemoPatient === true;

  const patientPanelRows = useMemo(
    () => loadPatientPanelRows(clinicianRegistry, {
      includeArchived: true,
      includeDemo: showDemoPatients,
    }),
    [clinicianRegistry, showDemoPatients]
  );

  const clinicianAttentionRows = useMemo(
    () => clinicianReportRowsFromCases(clinicianCases, {
      report,
      caseEntry: providerInitialCase,
      intakeProfile,
    }),
    [clinicianCases, report, providerInitialCase, intakeProfile]
  );

  const pendingClinicianSubmissions = useMemo(
    () => clinicianSubmissions.filter((submission) => (
      submission.status === "submitted"
      || submission.status === "viewed"
      || submission.status === "accepted"
    )),
    [clinicianSubmissions]
  );

  // The Dashboard's Review requested bucket is the clinician Inbox queue.
  // Build it from the same submission records so the count and rows cannot
  // drift from what the clinician sees in Inbox.
  const dashboardPatientRows = useMemo(() => [
    ...patientPanelRows.filter((row) => (
      (row.workflowBucket || row.patient?.workflowBucket)
      !== WORKFLOW_BUCKET.NEEDS_CLINICIAN_REVIEW
    )),
    ...pendingClinicianSubmissions.map((submission) => ({
      id: `submission:${submission.id}`,
      patientId: submission.clinicianPatientId,
      workflowBucket: WORKFLOW_BUCKET.NEEDS_CLINICIAN_REVIEW,
      submission,
      latestReview: null,
      display: {
        name: submission.patientName || "Patient",
        patientStatusLabel: "Shared with you",
        latestReviewStatusLabel: submission.status === "accepted"
          ? "In review"
          : (submission.status === "viewed" ? "Viewed" : "Awaiting response"),
        diagnoses: `${submission.medicationCount || 0} medicines · ${submission.severity || "untriaged"} priority`,
      },
    })),
  ], [patientPanelRows, pendingClinicianSubmissions]);

  const lifecycleCounts = {
    ...workflowCounts,
    [WORKFLOW_BUCKET.NEEDS_CLINICIAN_REVIEW]: pendingClinicianSubmissions.length,
  };

  function refreshRegistryState(registry, settings = clinicianWorkspace.settings) {
    const repaired = repairRegistryPatientLinks(registry);
    saveClinicianRegistry(repaired);
    setClinicianRegistry(repaired);
    setWorkflowCounts(dashboardWorkflowCounts(repaired, { includeDemo: settings?.showDemoPatient === true }));
    setClinicianCases(loadClinicianCasesFromRegistry(repaired, settings));
  }

  function syncRegistryState(registry, settings = clinicianWorkspace.settings) {
    const saved = saveClinicianRegistry(registry);
    refreshRegistryState(saved, settings);
    return saved;
  }

  const activePatient = activePatientId
    ? getPatient(clinicianRegistry, activePatientId)
    : null;

  const draftIntakes = useMemo(
    () => listDraftIntakesFromRegistry(clinicianRegistry),
    [clinicianRegistry],
  );

  async function reloadRegistryFromServer(settings = clinicianWorkspace.settings) {
    const previous = clinicianRegistry;
    const loaded = await tryLoadRegistryHybrid(previous, {
      includeDemo: settings?.showDemoPatient === true,
      includeArchived: true,
    });
    setRegistryOffline(Boolean(loaded.offline));
    const registry = loaded.offline
      ? previous
      : mergeRegistryPatientNames(loaded.registry, previous);
    refreshRegistryState(registry, settings);
    return registry;
  }

  function persistClinicianWorkspace(nextWorkspace) {
    const saved = saveClinicianWorkspace(provider?.email, nextWorkspace);
    setClinicianWorkspace(saved);
    return saved;
  }

  function handleClinicianSettingsChange(patch) {
    const next = updateSettings(clinicianWorkspace, patch);
    persistClinicianWorkspace(next);
    if (patch.showDemoPatient === true) {
      let registry = ensureDemoCasesInRegistry(clinicianRegistry, next.settings);
      syncRegistryState(registry, next.settings);
    }
    if (patch.showDemoPatient === false) {
      setClinicianCases((current) => current.filter((item) => item.id !== SPARC_DEMO_CASE_ID));
    }
  }

  function reloadSparcDemoCase() {
    const demo = buildSparcDemoCase();
    const registry = upsertClinicianCase(demo);
    setClinicianCases(registry);
    setClinicianRegistry(loadClinicianRegistry());
  }

  function openPatientDetail(row) {
    const patientId = row?.patientId || row?.patient?.id;
    if (!patientId) return;
    setActivePatientId(patientId);
    setScreen("clinician-patient");
  }

  async function handleArchivePatient(patientId, reason) {
    const patient = getPatient(clinicianRegistry, patientId);
    const next = await persistPatientArchive(patientId, {
      reason,
      recordVersion: patient?.recordVersion,
      localRegistry: clinicianRegistry,
      actor: provider?.email || "clinician",
    });
    refreshRegistryState(next);
    if (activePatientId === patientId) {
      setActivePatientId(null);
      setScreen("clinician-patients");
    }
  }

  async function handleRestorePatient(patientId) {
    const patient = getPatient(clinicianRegistry, patientId);
    const next = await persistPatientRestore(patientId, {
      recordVersion: patient?.recordVersion,
      localRegistry: clinicianRegistry,
      actor: provider?.email || "clinician",
    });
    refreshRegistryState(next);
  }

  async function handleDeletePatient(patientId) {
    const patient = getPatient(clinicianRegistry, patientId);
    if (!patient) return;
    if (patient.status !== PATIENT_STATUS.ARCHIVED) {
      window.alert("Archive this patient first. Only archived patients can be permanently deleted.");
      return;
    }
    const label = patient.displayName || "this patient";
    if (!window.confirm(`Permanently delete “${label}”? This cannot be undone.`)) {
      return;
    }
    const reviewIds = listReviewsForPatient(clinicianRegistry, patientId).map((review) => review.id);
    try {
      const next = await persistPatientDelete(patientId, {
        recordVersion: patient?.recordVersion,
        localRegistry: clinicianRegistry,
        actor: provider?.email || "clinician",
      });
      refreshRegistryState(next);
      persistClinicianWorkspace(removeInboxItemsForCases(clinicianWorkspace, reviewIds));
      setClinicianSubmissions((current) => current.filter((item) => item.clinicianPatientId !== patientId));
      if (activePatientId === patientId) {
        setActivePatientId(null);
        setScreen("clinician-patients");
      }
      if (providerInitialCase?.patientId === patientId) {
        setProviderInitialCase(null);
        setReport(null);
      }
    } catch (error) {
      window.alert(error?.message || "Could not delete this patient.");
    }
  }

  async function handleMergePatients(sourcePatientId, targetPatientId) {
    if (!sourcePatientId || !targetPatientId) return;
    const source = getPatient(clinicianRegistry, sourcePatientId);
    const target = getPatient(clinicianRegistry, targetPatientId);
    const next = await persistPatientMerge({
      sourcePatientId,
      targetPatientId,
      sourceVersion: source?.recordVersion,
      targetVersion: target?.recordVersion,
      localRegistry: clinicianRegistry,
      actor: provider?.email || "clinician",
    });
    refreshRegistryState(next);
    if (activePatientId === sourcePatientId) {
      setActivePatientId(targetPatientId);
    }
  }

  function openReviewById(reviewId) {
    const entry = clinicianCases.find((item) => item.id === reviewId)
      || buildCaseEntryFromReview(clinicianRegistry, reviewId);
    if (entry?.report) {
      openCompletedReviewFromPanel({ caseEntry: entry, id: entry.id });
    }
  }

  function openClinicianCaseById(caseId) {
    const entry = clinicianCases.find((item) => item.id === caseId);
    if (entry) openClinicianCase(entry);
  }

  function handleFindingDisposition(finding, status) {
    const caseId = report?.caseId || providerInitialCase?.id;
    if (!caseId || !finding?.id) return;
    const patientName = report?.summary?.patient?.name || "Patient";
    persistClinicianWorkspace(recordFindingDisposition({
      workspace: clinicianWorkspace,
      caseId,
      patientName,
      finding,
      status,
    }));
  }

  function handleCompleteTask(taskId) {
    persistClinicianWorkspace(updateTaskStatus(clinicianWorkspace, taskId, "completed"));
  }

  function handleInboxMarkRead(inboxId) {
    persistClinicianWorkspace(markInboxRead(clinicianWorkspace, inboxId));
  }

  function handleDeleteClinicalActivity(item) {
    if (!item?.id) return;
    persistClinicianWorkspace(removeInboxItem(clinicianWorkspace, item.id));
  }

  async function handleDismissInboxSubmission(submission) {
    if (!submission?.id) return;
    if (submission.status !== "declined" && submission.status !== "completed") {
      window.alert("Decline or complete this request before removing it from your inbox.");
      return;
    }
    try {
      await deleteClinicianInboxSubmission(submission.id);
      setClinicianSubmissions((current) => current.filter((item) => item.id !== submission.id));
    } catch (error) {
      window.alert(error?.message || "Could not remove this request.");
    }
  }

  function chooseRole(nextRole) {
    setRole(nextRole);
    if (nextRole === "clinician") {
      if (authToken) setClinicianAuthToken(authToken);
      setScreen(provider?.verified && authToken ? "clinician-home" : "clinician-login");
      return;
    }
    if (patientSession?.sessionToken) {
      setPatientAuthToken(patientSession.sessionToken);
      setPatientHomeReturnScreen("landing");
      setScreen("patient-home");
      return;
    }
    setAuthReturnScreen("landing");
    setScreen("patient-auth");
  }

  function continuePatientAsGuest() {
    setRole("patient");
    setPatientHomeReturnScreen("patient-auth");
    clearGuestPatientWorkflow({ remountPatientHome: true });
    setScreen("patient-home");
  }

  function backFromPatientHome() {
    const target = patientHomeReturnScreen || "patient-auth";
    if (!patientSession) {
      clearGuestPatientWorkflow({ remountPatientHome: true });
    }
    if (target === "landing") {
      resetToLanding();
      return;
    }
    setScreen(target);
  }

  function backFromPatientAuth() {
    if (authReturnScreen === "landing") {
      resetToLanding();
      return;
    }
    if (!patientSession && authReturnScreen === "patient-home" && !pendingPatientSave) {
      clearGuestPatientWorkflow({ remountPatientHome: true });
    }
    setScreen(authReturnScreen || "patient-home");
  }

  function handleClinicianNav(item) {
    if (!item?.screen) return;
    if (isClinicianReviewScreen(item.screen) && !report) {
      if (
        item.screen === "clinical-mission-control"
        && (activeDraftId || screen === "provider-home")
      ) {
        setScreen("provider-home");
        return;
      }
      setScreen("clinician-home");
      return;
    }
    if (
      item.screen === "clinician-home"
      || item.screen === "clinician-patients"
      || item.screen === "clinician-reports"
    ) {
      void reloadRegistryFromServer().catch(() => {
        refreshRegistryState(repairRegistryPatientLinks(clinicianRegistry));
      });
    }
    if (item.screen === "clinician-inbox") {
      setClinicianSubmissionsLoading(true);
      setClinicianSubmissionsError(null);
      fetchClinicianSubmissionInbox()
        .then((result) => {
          setClinicianSubmissions(Array.isArray(result?.submissions) ? result.submissions : []);
        })
        .catch((err) => {
          setClinicianSubmissionsError(err?.message || "Could not load the clinician Inbox.");
        })
        .finally(() => setClinicianSubmissionsLoading(false));
    }
    setScreen(item.screen);
  }

  async function openClinicianSubmission(submission) {
    if (!submission?.id || !submission?.clinicianReviewId) return;
    setClinicianSubmissionsError(null);
    try {
      // The handoff snapshot is immutable and remains the source of truth even
      // if a local clinician registry is reset or repaired independently.
      const detail = await fetchClinicianSubmission(submission.id);
      const hydratedSubmission = detail?.submission || submission;
      const sharedReview = hydratedSubmission.review;
      let entry = null;
      try {
        const registry = await reloadRegistryFromServer();
        entry = buildCaseEntryFromReview(registry, submission.clinicianReviewId);
      } catch {
        // The submitted snapshot below is sufficient to open the review.
      }
      if (!entry?.report && sharedReview?.report) {
        const profile = sharedReview.intakeProfile
          || sharedReview.report?.intakeProfile
          || null;
        entry = {
          id: hydratedSubmission.clinicianReviewId,
          patientId: hydratedSubmission.clinicianPatientId,
          reviewId: hydratedSubmission.clinicianReviewId,
          name: hydratedSubmission.patientName || "Patient",
          report: profile
            ? { ...sharedReview.report, intakeProfile: profile }
            : sharedReview.report,
          intakeProfile: profile,
        };
      }
      if (!entry?.report) {
        throw new Error("The patient report could not be loaded from this submission.");
      }
      openCompletedReviewFromPanel({ caseEntry: entry });
      const viewed = await markClinicianSubmissionViewed(submission.id);
      if (viewed?.submission) {
        setClinicianSubmissions((current) => current.map((item) => (
          item.id === submission.id ? viewed.submission : item
        )));
      }
    } catch (err) {
      setClinicianSubmissionsError(err?.message || "Could not open the submitted review.");
    }
  }

  async function handleClinicianSubmissionDecision(submission, action) {
    if (!submission?.id) return null;
    setClinicianSubmissionsError(null);
    try {
      const result = await decideClinicianSubmission(submission.id, action);
      if (result?.submission) {
        setClinicianSubmissions((current) => current.map((item) => (
          item.id === submission.id ? result.submission : item
        )));
      }
      return result;
    } catch (err) {
      setClinicianSubmissionsError(err?.message || "Could not update this review request.");
      throw err;
    }
  }

  const loadClinicianSubmissionMessages = useCallback(
    (submissionId) => fetchClinicianSubmissionMessages(submissionId),
    [],
  );

  const sendClinicianMessage = useCallback(
    (submissionId, body) => sendClinicianSubmissionMessage(submissionId, body),
    [],
  );

  async function handleCompleteClinicianSubmission(submission, note) {
    if (!submission?.id) throw new Error("This review is not linked to a patient submission.");
    const result = await completeClinicianSubmission(submission.id, note);
    if (result?.submission) {
      setClinicianSubmissions((current) => current.map((item) => (
        item.id === submission.id ? result.submission : item
      )));
      if (result.submission.clinicianPatientId) {
        setActivePatientId(result.submission.clinicianPatientId);
      }
    }
    await reloadRegistryFromServer();
    return result;
  }

  async function startNewClinicianIntake() {
    const result = await persistStartDraftReview({
      displayName: "New patient",
      actor: provider?.email || "clinician",
      localRegistry: clinicianRegistry,
    });
    refreshRegistryState(result.registry);
    const reviewId = result.review.id;
    setActiveDraftId(reviewId);
    setReport(null);
    setIntakeProfile(null);
    setProviderInitialCase(null);
    setProviderWorkspace({
      showIntake: true,
      messages: [
        { id: `${reviewId}-review-form`, role: "system", kind: "review_form" },
      ],
    });
    setProviderHomeKey((key) => key + 1);
    setScreen("provider-home");
  }

  async function startNewClinicianReview() {
    await startNewClinicianIntake();
  }

  async function resumeClinicianDraft(draft) {
    if (!draft?.id) return;
    let currentDraft = draft;
    try {
      // Prefer server state so stale local draft rows do not reopen completed work.
      const registry = await reloadRegistryFromServer();
      const serverReview = registry.reviews?.find((review) => review.id === draft.id);
      if (!serverReview) {
        setActiveDraftId(null);
        setScreen("clinician-home");
        return;
      }
      if (serverReview.status !== REVIEW_STATUS.DRAFT) {
        const entry = buildCaseEntryFromReview(registry, serverReview.id);
        if (entry?.report) {
          openCompletedReviewFromPanel({ caseEntry: entry, id: entry.id });
        } else if (serverReview.patientId) {
          setActivePatientId(serverReview.patientId);
          setScreen("clinician-patient");
        }
        return;
      }
      currentDraft = {
        ...draft,
        patientId: serverReview.patientId || draft.patientId,
        intakeStep: serverReview.intakeStep || draft.intakeStep,
        initialProfile: serverReview.intakeProfile
          || serverReview.workspace?.initialProfile
          || draft.initialProfile
          || null,
        workspace: serverReview.workspace || draft.workspace || null,
      };
    } catch {
      // Offline fallback: resume the registry snapshot already rendered.
    }

    const draftMessages = (currentDraft.workspace?.messages || []).filter((message) => !(
      message?.role === "user"
      && String(message?.text || "").startsWith("Run demo case:")
    ));
    const resumedWorkspace = {
      ...(currentDraft.workspace || {}),
      showIntake: true,
      initialProfile: currentDraft.initialProfile
        || currentDraft.workspace?.initialProfile
        || null,
      messages: draftMessages.some((message) => message?.kind === "review_form")
        ? draftMessages
        : [
            ...draftMessages,
            { id: `${currentDraft.id}-review-form`, role: "system", kind: "review_form" },
          ],
    };
    setActiveDraftId(currentDraft.id);
    if (currentDraft.patientId) setActivePatientId(currentDraft.patientId);
    setProviderWorkspace(resumedWorkspace);
    setProviderInitialCase(null);
    setIntakeProfile(currentDraft.initialProfile || null);
    setReport(null);
    setProviderHomeKey((key) => key + 1);
    setScreen("provider-home");
  }

  async function handleStartFollowUpReview(reviewId) {
    const result = await persistFollowUpReview(reviewId, {
      localRegistry: clinicianRegistry,
      actor: provider?.email || "clinician",
    });
    refreshRegistryState(result.registry);
    if (result.review?.id) {
      await resumeClinicianDraft({
        id: result.review.id,
        label: activePatient?.displayName || "Follow-up review",
        intakeStep: result.review.intakeStep || "describe_patient",
        intakeStepLabel: "Continue intake",
        initialProfile: result.review.intakeProfile || null,
        workspace: result.review.workspace || null,
      });
    }
  }

  async function handleDraftUpdate(draft) {
    if (!draft?.id || isReviewDraftingBlocked(draft.id)) return;
    const review = clinicianRegistry.reviews?.find((item) => item.id === draft.id);
    if (review?.status === "completed" || review?.readOnly) return;
    const next = await persistDraftUpdate(draft.id, {
      intakeProfile: draft.initialProfile,
      workspace: draft.workspace,
      intakeStep: draft.intakeStep,
      recordVersion: review?.recordVersion,
    }, {
      localRegistry: clinicianRegistry,
      actor: provider?.email || "clinician",
    });
    refreshRegistryState(next);
  }

  function leaveProviderHomeToPanel() {
    setScreen("clinician-home");
  }

  function startNewPatientReview() {
    setReport(null);
    setPatientInitialCase(null);
    if (!patientSession) {
      setIntakeProfile(null);
    }
    setPatientHomeKey((key) => key + 1);
    setScreen("patient-home");
  }

  async function handleSaveClinicianCase({ id, analysis, intakeProfile: profile, name }) {
    setClinicianSavingCase(true);
    try {
      const registry = clinicianRegistry;
      const review = getReview(registry, id);
      const patientId = review?.patientId || providerInitialCase?.patientId || null;
      const patient = patientId ? getPatient(registry, patientId) : null;
      const entry = {
        ...buildClinicianCase({
          id,
          analysis,
          intakeProfile: profile,
          name,
          patientId,
        }),
        recordVersion: review?.recordVersion ?? providerInitialCase?.recordVersion ?? null,
        patientRecordVersion: patient?.recordVersion ?? null,
      };
      const result = await persistCaseSave(entry, {
        localRegistry: registry,
        actor: provider?.email || "clinician",
      });
      const repaired = repairRegistryPatientLinks(result.registry);
      refreshRegistryState(repaired);
      const saved = buildCaseEntryFromReview(repaired, id);
      if (!saved) {
        throw new Error("Could not save this review to the patient registry.");
      }
      setProviderInitialCase(saved);
      setIntakeProfile(saved.intakeProfile);
      setReport(saved.report);
      return saved;
    } finally {
      setClinicianSavingCase(false);
    }
  }

  function openClinicianCase(entry) {
    if (!entry?.report) return;
    openCompletedReviewFromPanel({ caseEntry: entry, id: entry.id });
  }

  function openCompletedReviewFromPanel(row) {
    const entry = row?.caseEntry || row;
    if (!entry?.report) return;
    const reportPatient = entry.report?.summary?.patient || {};
    const report = entry.name && (!reportPatient.name || reportPatient.name === "Unknown patient")
      ? {
          ...entry.report,
          summary: {
            ...entry.report.summary,
            patient: { ...reportPatient, name: entry.name },
          },
        }
      : entry.report;
    const registration = prepareClinicianReviewRegistration(report, {
      caseId: entry.id,
      caseName: entry.name,
      intakeProfile: entry.intakeProfile || entry.report?.intakeProfile || null,
    });
    setProviderInitialCase(registration.caseEntry);
    setIntakeProfile(registration.normalized.intakeProfile || null);
    setReport(registration.normalized);
    setScreen("clinical-mission-control");
  }

  function returnToReviewedPatient() {
    const registryReview = activeCaseId ? getReview(clinicianRegistry, activeCaseId) : null;
    const patientId = activeSavedCase?.patientId
      || providerInitialCase?.patientId
      || registryReview?.patientId
      || null;
    if (patientId) {
      setActivePatientId(patientId);
      setScreen("clinician-patient");
      return;
    }
    setScreen("clinician-home");
  }

  async function handleArchiveCurrentCase() {
    const entry = activeSavedCase;
    if (!entry?.id) return;
    const label = entry.name || "this review";
    if (!window.confirm(`Archive “${label}”? You can restore the patient from Archived patients later.`)) {
      return;
    }
    const patientId = entry.patientId || getReview(clinicianRegistry, entry.id)?.patientId;
    if (patientId) {
      const patient = getPatient(clinicianRegistry, patientId);
      const next = await persistPatientArchive(patientId, {
        reason: "Archived from review",
        recordVersion: patient?.recordVersion,
        localRegistry: clinicianRegistry,
        actor: provider?.email || "clinician",
      });
      refreshRegistryState(next);
    } else {
      handleDeleteClinicianCase(entry);
    }
    setReport(null);
    setProviderInitialCase(null);
    setScreen("clinician-home");
  }

  function handleDeleteClinicianCase(entry) {
    if (!entry?.id) return;
    const cases = deleteClinicianCase(entry.id, {
      reason: "Archived from saved cases",
      actor: provider?.email || "clinician",
    });
    setClinicianCases(cases);
    setClinicianRegistry(loadClinicianRegistry());
    if (providerInitialCase?.id === entry.id) {
      setProviderInitialCase(null);
    }
  }

  async function handleSavePatientReview({
    id,
    analysis,
    intakeProfile: profile,
    name,
    helpIntent,
    findingsVariant,
    sessionType = "analysis",
    messages = null,
    qaMeta = null,
  }) {
    // Guests persist locally; authenticated sessions upsert to the server.
    // loadPatientReviewsForSession merges local → account on sign-in.
    const entry = buildPatientCase({
      id,
      analysis,
      intakeProfile: profile,
      name,
      helpIntent,
      findingsVariant,
      sessionType,
      messages,
      qaMeta,
    });
    try {
      const result = await savePatientReviewForSession(patientSession, entry);
      if (!result.saved || !result.entry) return null;
      setPatientCases(result.cases);
      if (entry.report) setReport(entry.report);
      return result.entry;
    } catch {
      return null;
    }
  }

  async function handleDeletePatientCase(entry) {
    if (!entry?.id) return;
    try {
      const cases = await deletePatientReviewForSession(patientSession, entry.id);
      setPatientCases(cases);
    } catch {
      return;
    }
    if (patientInitialCase?.id === entry.id) {
      setPatientInitialCase(null);
    }
  }

  function openPatientCase(entry) {
    if (!isPatientCaseOpenable(entry)) return;
    setPatientInitialCase(entry);
    setReport(entry.report || null);
    setPatientHomeKey((key) => key + 1);
    setScreen("patient-home");
  }

  function resetToLanding() {
    setRole(null);
    setReport(null);
    setScreen("landing");
    setPatientHomeKey((key) => key + 1);
  }

  function goHome() {
    resetToLanding();
  }

  function openPatientAuth(returnScreen = "patient-home") {
    setAuthReturnScreen(returnScreen);
    setScreen("patient-auth");
  }

  const requirePatientSignIn = useCallback(() => {
    setPatientAuthToken(null);
    clearPatientSession();
    setPatientSession(null);
    setRole("patient");
    setAuthReturnScreen("patient-home");
    setScreen("patient-login");
  }, []);

  function beginPatientAccountSave(payload, destination) {
    // Always navigate to auth — never leave the guest on a dead prompt.
    if (payload) {
      try {
        const draft = { ...buildPatientCase(payload), pendingSave: true };
        setPendingPatientSave(payload);
        setPatientInitialCase(draft);
        setReport(draft.report || null);
      } catch {
        setPendingPatientSave(payload);
      }
    }
    setAuthReturnScreen("patient-home");
    setScreen(destination || "patient-auth");
  }

  async function handlePatientSignedIn(session) {
    setPatientAuthToken(session?.sessionToken || null);
    setPatientSession(session);
    savePatientSession(session);
    setRole("patient");
    setPatientHomeReturnScreen(screen);
    if (pendingPatientSave) {
      setPatientHomeReturnScreen("landing");
      const draft = buildPatientCase(pendingPatientSave);
      try {
        const result = await savePatientReviewForSession(session, draft);
        if (result.saved && result.entry) {
          setPatientCases(result.cases);
          setPatientInitialCase(result.entry);
          setReport(result.entry.report || null);
        } else {
          setPatientInitialCase({ ...draft, pendingSave: true });
        }
      } catch {
        setPatientInitialCase({ ...draft, pendingSave: true });
        setPatientCases(loadPatientCases());
      }
      setPendingPatientSave(null);
      setPatientHomeKey((key) => key + 1);
      setScreen("patient-home");
      return;
    }
    setScreen("patient-home");
    loadPatientReviewsForSession(session)
      .then((reviews) => setPatientCases(reviews))
      .catch(() => setPatientCases(loadPatientCases()));
  }

  useEffect(() => {
    if (screen !== "patient-home" || patientSession) return undefined;
    const token = getPatientAuthToken();
    if (!token) return undefined;

    let cancelled = false;
    (async () => {
      try {
        const result = await patientMe();
        if (cancelled) return;
        const session = {
          email: result?.patient?.email || "",
          name: result?.patient?.name || null,
          method: "oauth",
          sessionToken: token,
          signedInAt: new Date().toISOString(),
        };
        setPatientSession(session);
        savePatientSession(session);
        setRole("patient");
        const reviews = await loadPatientReviewsForSession(session);
        if (!cancelled) setPatientCases(reviews);
      } catch {
        if (!cancelled) setPatientAuthToken(null);
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [screen, patientSession]);

  useEffect(() => {
    if (screen !== "patient-home" || !patientSession?.sessionToken) return undefined;
    let cancelled = false;
    setPatientAuthToken(patientSession.sessionToken);
    patientMe().catch(() => {
      if (!cancelled) requirePatientSignIn();
    });
    return () => {
      cancelled = true;
    };
  }, [requirePatientSignIn, screen, patientSession?.sessionToken]);

  async function handlePatientSignOut() {
    const token = patientSession?.sessionToken;
    if (token) {
      try {
        await patientLogout();
      } catch {
        // ignore network errors on sign-out
      }
    }
    setPatientAuthToken(null);
    clearPatientSession();
    setPatientSession(null);
    resetToLanding();
  }

  function openClinicianSignIn() {
    setRole("clinician");
    setScreen(provider?.verified && authToken ? "clinician-home" : "clinician-login");
  }

  function handleProviderSignedIn({ session_token: sessionToken, provider: nextProvider }) {
    setAuthToken(sessionToken);
    setClinicianAuthToken(sessionToken);
    setProvider(nextProvider);
    persistProvider(nextProvider);
    setRole("clinician");
    setScreen("clinician-home");
  }

  async function handleClinicianSignOut() {
    const token = authToken;
    if (token) {
      try {
        await clinicianLogout();
      } catch {
        // ignore network errors on sign-out
      }
    }
    clearProviderSession();
    setProvider(null);
    setAuthToken(null);
    resetToLanding();
  }

  function handleAnalyzed(analysis, profile = null) {
    const nextProfile = profile ?? analysis?.intakeProfile ?? null;
    const next = nextProfile ? { ...analysis, intakeProfile: nextProfile } : analysis;
    if (role === "clinician") {
      const normalized = normalizeClinicianAnalysis(next, { intakeProfile: nextProfile });
      setIntakeProfile(normalized.intakeProfile || null);
      setReport(normalized);
      return normalized;
    }
    if (!patientSession) {
      return null;
    }
    setIntakeProfile(nextProfile);
    setReport(next);
    return next;
  }

  async function completeClinicianReview(analysis, options = {}) {
    const reviewIdHint = options.caseId || options.draftId || activeDraftId || null;
    const existingReview = reviewIdHint ? getReview(clinicianRegistry, reviewIdHint) : null;
    const existingPatient = existingReview?.patientId
      ? getPatient(clinicianRegistry, existingReview.patientId)
      : null;
    const preservedName = String(
      options.caseName
      || existingPatient?.displayName
      || ""
    ).trim() || "New patient";

    const registration = prepareClinicianReviewRegistration(analysis, {
      ...options,
      caseName: preservedName,
    });
    const reviewId = registration.caseEntry.id;
    if (reviewId) blockReviewDrafting(reviewId);
    try {
      const review = getReview(clinicianRegistry, reviewId);
      if (review?.status === "completed" || review?.readOnly) {
        setIntakeProfile(registration.normalized.intakeProfile || null);
        setReport(registration.normalized);
        setProviderInitialCase(registration.caseEntry);
        setScreen(registration.screen);
        return registration.normalized;
      }
      const caseEntry = {
        ...registration.caseEntry,
        name: preservedName,
        patientId: registration.caseEntry.patientId || review?.patientId || null,
        recordVersion: review?.recordVersion ?? null,
      };
      // Navigate to Mission Control immediately so clinicians are not left on
      // the intake form while the completed review is persisted.
      setIntakeProfile(registration.normalized.intakeProfile || null);
      setReport(registration.normalized);
      setProviderInitialCase(caseEntry);
      if (options.workspace) {
        setProviderWorkspace({ ...options.workspace, showIntake: false });
      }
      const draftToRemove = options.draftId || activeDraftId;
      if (draftToRemove) {
        setActiveDraftId(null);
      }
      setScreen(registration.screen);

      try {
        const result = await persistCompletedReview(caseEntry, {
          localRegistry: clinicianRegistry,
          actor: provider?.email || "clinician",
        });
        refreshRegistryState(repairRegistryPatientLinks(result.registry));
      } catch (err) {
        console.error("Could not persist completed clinician review:", err);
      }
      return registration.normalized;
    } finally {
      if (reviewId) unblockReviewDrafting(reviewId);
    }
  }

  function handleProviderAnalysisComplete(analysis, profile, workspace, draftId) {
    void completeClinicianReview(analysis, {
      intakeProfile: profile,
      caseId: workspace?.caseId,
      workspace,
      draftId,
    });
  }

  function openRecent(entry) {
    if (!entry.report) return;
    if (role === "patient") {
      setReport(entry.report);
      setScreen("patient-report");
      return;
    }
    completeClinicianReview(entry.report, {
      intakeProfile: entry.report?.intakeProfile || null,
    });
  }

  function openFullAnalysis(analysis, options = {}) {
    completeClinicianReview(analysis, options);
  }

  async function rerunClinicianAnalysis(profile) {
    setRerunningAnalysis(true);
    try {
      const analysis = await analyzeManual(intakePayloadFromProfile(profile));
      completeClinicianReview(analysis, { intakeProfile: profile });
    } finally {
      setRerunningAnalysis(false);
    }
  }

  const isPatientFlow = role === "patient" && (
    screen === "patient-home"
    || screen === "patient-auth"
    || screen === "patient-login"
    || screen === "patient-register"
    || screen === "patient-forgot-password"
    || screen === "patient-report"
    || screen === "start"
    || screen === "intake"
  );

  const isClinicianShell = role === "clinician" && (
    screen === "clinician-home"
    || screen === "clinician-patients"
    || screen === "clinician-patient"
    || screen === "provider-home"
    || screen === "clinical-mission-control"
    || screen === "clinician-tasks"
    || screen === "clinician-inbox"
    || screen === "clinician-reports"
    || screen === "clinician-analytics"
    || screen === "clinician-settings"
    || screen === "clinician-guidelines"
    || screen === "report"
    || screen === "note"
  );

  const clinicianDisplayName = formatClinicianDisplayName(provider);
  const activeCaseId = report?.caseId || providerInitialCase?.id || null;
  const activeSavedCase = useMemo(() => {
    if (!activeCaseId) return providerInitialCase;
    return clinicianCases.find((item) => item.id === activeCaseId) || providerInitialCase;
  }, [activeCaseId, clinicianCases, providerInitialCase]);
  const activeCaseSaved = Boolean(activeSavedCase?.report);
  const activeReviewPatientDisplayName = useMemo(() => {
    const patientId = activeSavedCase?.patientId
      || providerInitialCase?.patientId
      || (activeCaseId ? getReview(clinicianRegistry, activeCaseId)?.patientId : null)
      || activePatientId
      || null;
    if (!patientId) return activeSavedCase?.name || null;
    const patient = getPatient(clinicianRegistry, patientId);
    const name = String(patient?.displayName || activeSavedCase?.name || "").trim();
    return name || null;
  }, [
    activeSavedCase,
    providerInitialCase,
    activeCaseId,
    clinicianRegistry,
    activePatientId,
  ]);
  const activeCaseDispositions = activeCaseId
    ? (clinicianWorkspace.dispositions?.[activeCaseId] || {})
    : {};
  const activeSubmission = activeCaseId
    ? clinicianSubmissions.find((item) => item.clinicianReviewId === activeCaseId) || null
    : null;
  const clinicianReviewNav = useMemo(() => ({
    hasActiveReview: Boolean(
      role === "clinician"
      && (report || activeDraftId || screen === "provider-home")
    ),
    hasCompletedReview: Boolean(report),
    activeReviewScreen: reviewNavActiveIdForScreen(screen),
    items: CLINICIAN_REVIEW_NAV_ITEMS,
    onNavigate: handleClinicianNav,
  }), [report, role, screen, activeDraftId]);

  return (
    <div className={`shell shell--${role || "entry"}`}>
      <header className="topbar">
        <button className="brand" type="button" onClick={goHome}>
          <OpenRxMark className="brand-mark" />
          <span>OpenRx</span>
        </button>
        {isPatientFlow && (
          <span className="role-chip role-chip--patient">Patient</span>
        )}
        {role === "clinician" && provider?.verified && (
          <span className="role-chip role-chip--clinician">Clinician</span>
        )}
        <div className="topbar-actions">
          {role === "clinician" && provider?.verified && authToken ? (
            <>
              {clinicianDisplayName && (
                <span className="topbar-clinician-name">
                  {clinicianDisplayName}
                </span>
              )}
              <button className="topbar-signin" type="button" onClick={handleClinicianSignOut}>
                Sign out
              </button>
            </>
          ) : role === "patient" && patientSession ? (
            <>
              <span className="topbar-user">{patientSession.email}</span>
              <button className="topbar-signin" type="button" onClick={handlePatientSignOut}>
                Sign out
              </button>
            </>
          ) : isPatientFlow ? (
            <button className="topbar-signin" type="button" onClick={() => openPatientAuth(screen)}>
              Sign in
            </button>
          ) : null}
        </div>
      </header>

      <main className={`content ${isClinicianShell || screen === "patient-home" ? "content--wide" : ""}`}>
        <ClinicianReviewNavProvider value={clinicianReviewNav}>
        <Suspense fallback={<ScreenFallback />}>
        {screen === "landing" && <Landing onChooseRole={chooseRole} />}

        {screen === "patient-auth" && (
          <PatientAuthHub
            onEmailSignIn={() => setScreen("patient-login")}
            onClinicianSignIn={openClinicianSignIn}
            onSignedIn={handlePatientSignedIn}
            onContinueAsGuest={continuePatientAsGuest}
            onBack={backFromPatientAuth}
          />
        )}

        {screen === "patient-login" && (
          <PatientLogin
            onSignedIn={handlePatientSignedIn}
            onRegister={() => setScreen("patient-register")}
            onForgotPassword={() => setScreen("patient-forgot-password")}
            onBack={() => setScreen("patient-auth")}
          />
        )}

        {screen === "patient-register" && (
          <PatientRegister
            onSignedIn={handlePatientSignedIn}
            onLogin={() => setScreen("patient-login")}
            onBack={() => setScreen("patient-auth")}
          />
        )}

        {screen === "patient-forgot-password" && (
          <PatientForgotPassword
            onLogin={() => setScreen("patient-login")}
            onBack={() => setScreen("patient-login")}
          />
        )}

        {screen === "clinician-login" && (
          <ClinicianLogin
            onSignedIn={handleProviderSignedIn}
            onRegister={() => setScreen("clinician-register")}
            onForgotPassword={() => setScreen("clinician-forgot-password")}
            onBack={goHome}
          />
        )}

        {screen === "clinician-register" && (
          <ClinicianRegister
            onLogin={() => setScreen("clinician-login")}
            onBack={() => setScreen("clinician-login")}
          />
        )}

        {screen === "clinician-verify-email" && (
          <ClinicianVerifyEmail
            token={authDeepLink?.token}
            onLogin={() => setScreen("clinician-login")}
          />
        )}

        {screen === "clinician-forgot-password" && (
          <ClinicianForgotPassword
            onLogin={() => setScreen("clinician-login")}
            onBack={() => setScreen("clinician-login")}
          />
        )}

        {screen === "clinician-reset-password" && (
          <ClinicianResetPassword
            token={authDeepLink?.token}
            onLogin={() => setScreen("clinician-login")}
          />
        )}

        {screen === "clinician-home" && role === "clinician" && provider?.verified && authToken && (
          <ClinicianHome
            patientRows={dashboardPatientRows}
            workflowCounts={lifecycleCounts}
            draftIntakes={draftIntakes}
            clinicianName={clinicianDisplayName}
            onNavigate={handleClinicianNav}
            onOpenSubmission={openClinicianSubmission}
            onStartNewReview={startNewClinicianIntake}
            onResumeDraft={resumeClinicianDraft}
          />
        )}

        {screen === "clinician-patients" && role === "clinician" && provider?.verified && authToken && (
          <ClinicianPatients
            patientRows={patientPanelRows}
            draftIntakes={draftIntakes}
            onNavigate={handleClinicianNav}
            onOpenPatient={openPatientDetail}
            onOpenCompletedReview={openCompletedReviewFromPanel}
            onResumeDraft={resumeClinicianDraft}
            onStartNewReview={startNewClinicianIntake}
            onDeletePatient={handleDeletePatient}
          />
        )}

        {screen === "clinician-patient" && role === "clinician" && provider?.verified && authToken && (
          <ClinicianPatientDetail
            patient={activePatient}
            registry={clinicianRegistry}
            clinicianName={clinicianDisplayName}
            mergeCandidates={clinicianRegistry.patients || []}
            onNavigate={handleClinicianNav}
            onOpenReview={openReviewById}
            onArchivePatient={handleArchivePatient}
            onRestorePatient={handleRestorePatient}
            onDeletePatient={handleDeletePatient}
            onMergePatients={handleMergePatients}
            onStartFollowUpReview={handleStartFollowUpReview}
            onResumeDraft={resumeClinicianDraft}
          />
        )}

        {screen === "clinician-tasks" && role === "clinician" && provider?.verified && authToken && (
          <ClinicianTasks
            workspace={clinicianWorkspace}
            onNavigate={handleClinicianNav}
            onOpenCase={openClinicianCaseById}
            onCompleteTask={handleCompleteTask}
          />
        )}

        {screen === "clinician-inbox" && role === "clinician" && provider?.verified && authToken && (
          <ClinicianInbox
            workspace={clinicianWorkspace}
            submissions={clinicianSubmissions}
            loading={clinicianSubmissionsLoading}
            error={clinicianSubmissionsError}
            onNavigate={handleClinicianNav}
            onOpenCase={openClinicianCaseById}
            onOpenSubmission={openClinicianSubmission}
            onDecision={handleClinicianSubmissionDecision}
            onLoadMessages={loadClinicianSubmissionMessages}
            onSendMessage={sendClinicianMessage}
            onDownloadCompletionPdf={downloadClinicianCompletionPdf}
            onMarkRead={handleInboxMarkRead}
            onDismissSubmission={handleDismissInboxSubmission}
            onDeleteActivity={handleDeleteClinicalActivity}
          />
        )}

        {screen === "clinician-reports" && role === "clinician" && provider?.verified && authToken && (
          <ClinicianReports
            completedReviews={clinicianAttentionRows}
            onNavigate={handleClinicianNav}
            onOpenCompletedReview={openCompletedReviewFromPanel}
          />
        )}

        {screen === "clinician-analytics" && role === "clinician" && provider?.verified && authToken && (
          <ClinicianAnalytics
            attentionRows={clinicianAttentionRows}
            workspace={clinicianWorkspace}
            onNavigate={handleClinicianNav}
          />
        )}

        {screen === "clinician-settings" && role === "clinician" && provider?.verified && authToken && (
          <ClinicianSettings
            settings={clinicianWorkspace.settings}
            auditLog={clinicianRegistry.auditLog || []}
            onNavigate={handleClinicianNav}
            onChangeSettings={handleClinicianSettingsChange}
            onResetDemoPatient={reloadSparcDemoCase}
          />
        )}

        {screen === "clinician-guidelines" && role === "clinician" && provider?.verified && authToken && (
          <ClinicianGuidelines onNavigate={handleClinicianNav} />
        )}

        {screen === "provider-home" && role === "clinician" && provider?.verified && authToken && (
          <ClinicianReviewShell
            title="Patient review"
            onNavigate={handleClinicianNav}
            footerAction={(
              <button
                type="button"
                className="secondary-button cmc-nav-back"
                onClick={() => handleClinicianNav({ screen: "clinician-home" })}
              >
                Dashboard
              </button>
            )}
          >
            <ProviderHome
              key={providerHomeKey}
              provider={provider}
              initialCase={providerWorkspace?.messages?.length ? null : providerInitialCase}
              workspace={providerWorkspace}
              activeAnalysis={report}
              draftId={activeDraftId}
              savedCases={clinicianCases}
              onOpenSavedCase={openClinicianCase}
              onArchiveSavedCase={handleDeleteClinicianCase}
              onAnalysisComplete={handleProviderAnalysisComplete}
              onDraftUpdate={handleDraftUpdate}
              onLeaveToPanel={leaveProviderHomeToPanel}
              onNewReview={startNewClinicianReview}
              onSaveCase={handleSaveClinicianCase}
            />
          </ClinicianReviewShell>
        )}

        {screen === "patient-home" && role === "patient" && (
          <PatientHome
            key={patientHomeKey}
            patientSession={patientSession}
            initialCase={patientInitialCase}
            savedReviews={patientSession ? patientCases : []}
            onOpenSavedReview={openPatientCase}
            onDeleteSavedReview={patientSession ? handleDeletePatientCase : undefined}
            onSaveReview={handleSavePatientReview}
            onCreateAccountToSave={(payload) => beginPatientAccountSave(payload, "patient-register")}
            onSignInToSave={(payload) => beginPatientAccountSave(payload, "patient-login")}
            onRequireSignIn={requirePatientSignIn}
            onNewReview={startNewPatientReview}
            showBack
            onBack={backFromPatientHome}
            onAnalyzed={handleAnalyzed}
          />
        )}

        {screen === "start" && (
          <StartReview
            role={role}
            recents={recents.filter((r) => r.role === role)}
            onManualEntry={() => setScreen("intake")}
            onAnalyzed={(analysis) => {
              if (role === "patient") {
                handleAnalyzed(analysis);
                setScreen("patient-report");
                return;
              }
              completeClinicianReview(analysis);
            }}
            onOpenRecent={openRecent}
          />
        )}

        {screen === "intake" && (
          <Intake
            role={role || "clinician"}
            onAnalyzed={(analysis) => {
              if (role === "patient") {
                handleAnalyzed(analysis);
                setScreen("patient-report");
                return;
              }
              completeClinicianReview(analysis);
            }}
            onBack={() => setScreen(role === "clinician" ? "clinician-home" : "patient-home")}
          />
        )}

        {screen === "clinical-mission-control" && report && role === "clinician" && (
          <ClinicalMissionControl
            report={report}
            intakeProfile={intakeProfile || report.intakeProfile}
            clinicianName={clinicianDisplayName}
            patientDisplayName={activeReviewPatientDisplayName}
            caseId={activeCaseId}
            savedDispositions={activeCaseDispositions}
            onDispositionChange={handleFindingDisposition}
            onNavigate={handleClinicianNav}
            onDraftNote={() => {
              setNoteReturn("clinical-mission-control");
              setScreen("note");
            }}
            submission={activeSubmission}
            onSubmissionDecision={handleClinicianSubmissionDecision}
            onBack={returnToReviewedPatient}
            onSaveCase={handleSaveClinicianCase}
            onArchiveCase={handleArchiveCurrentCase}
            savedCaseName={activeSavedCase?.name || ""}
            caseSaved={activeCaseSaved}
            savingCase={clinicianSavingCase}
          />
        )}

        {screen === "report" && report && role === "clinician" && (
          <ClinicianReviewShell
            title="Full findings"
            onNavigate={handleClinicianNav}
            footerAction={(
              <button
                type="button"
                className="secondary-button cmc-nav-back"
                onClick={() => handleClinicianNav({ screen: "clinician-home" })}
              >
                Dashboard
              </button>
            )}
          >
            <ClinicianReport
              report={report}
              intakeProfile={intakeProfile || report.intakeProfile}
              onNewReview={startNewClinicianReview}
              onRerunAnalysis={rerunClinicianAnalysis}
              rerunning={rerunningAnalysis}
              onDraftNote={() => {
                setNoteReturn("report");
                setScreen("note");
              }}
              caseId={activeCaseId}
              onSaveCase={handleSaveClinicianCase}
              onArchiveCase={handleArchiveCurrentCase}
              savedCaseName={activeSavedCase?.name || ""}
              caseSaved={activeCaseSaved}
              savingCase={clinicianSavingCase}
            />
          </ClinicianReviewShell>
        )}

        {screen === "patient-report" && report && (
          <PatientReport report={report} onNewReview={goHome} />
        )}

        {screen === "note" && report && role === "clinician" && provider?.verified && authToken && (
          <ClinicianReviewShell
            title="Draft note"
            onNavigate={handleClinicianNav}
            footerAction={(
              <button
                type="button"
                className="secondary-button cmc-nav-back"
                onClick={() => handleClinicianNav({ screen: "clinician-home" })}
              >
                Dashboard
              </button>
            )}
          >
            <NoteBuilder
              report={report}
              onBack={() => setScreen(noteReturn || "clinical-mission-control")}
              submission={activeSubmission}
              onSendToPatient={activeSubmission?.status === "accepted"
                ? (note) => handleCompleteClinicianSubmission(activeSubmission, note)
                : undefined}
            />
          </ClinicianReviewShell>
        )}
        </Suspense>
        </ClinicianReviewNavProvider>
      </main>
    </div>
  );
}

export default App;
