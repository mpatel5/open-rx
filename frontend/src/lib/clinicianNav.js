export const CLINICIAN_NAV_ITEMS = [
  { id: "dashboard", label: "Dashboard", screen: "clinician-home" },
  { id: "patients", label: "Patients", screen: "clinician-patients" },
  { id: "tasks", label: "Tasks", screen: "clinician-tasks" },
  { id: "inbox", label: "Inbox", screen: "clinician-inbox" },
  { id: "reports", label: "Reports", screen: "clinician-reports" },
  { id: "analytics", label: "Analytics", screen: "clinician-analytics" },
  { id: "settings", label: "Settings", screen: "clinician-settings" },
];

export const CLINICIAN_REVIEW_NAV_ITEMS = [
  { id: "mission-control", label: "Mission Control", screen: "clinical-mission-control" },
  { id: "full-findings", label: "Full findings", screen: "report", requiresReport: true },
  { id: "draft-note", label: "Draft note", screen: "note", requiresReport: true },
];

const REVIEW_SCREENS = new Set(
  CLINICIAN_REVIEW_NAV_ITEMS.map((item) => item.screen)
);

export function isClinicianReviewScreen(screen) {
  return REVIEW_SCREENS.has(screen);
}

export function reviewNavActiveIdForScreen(screen) {
  if (screen === "provider-home") return "mission-control";
  return CLINICIAN_REVIEW_NAV_ITEMS.find((item) => item.screen === screen)?.id || null;
}
