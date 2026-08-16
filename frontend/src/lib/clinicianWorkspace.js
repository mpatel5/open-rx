const WORKSPACE_KEY_PREFIX = "openrx.clinician_workspace";

export const DEFAULT_CLINICIAN_SETTINGS = {
  showDemoPatient: false,
  sortPatientsByUrgency: true,
  createTaskOnAccept: true,
  notifyInboxOnFinding: true,
};

function storageKey(providerEmail) {
  const scope = String(providerEmail || "local").trim().toLowerCase() || "local";
  return `${WORKSPACE_KEY_PREFIX}:${scope}`;
}

export function emptyClinicianWorkspace() {
  return {
    tasks: [],
    inbox: [],
    dispositions: {},
    settings: { ...DEFAULT_CLINICIAN_SETTINGS },
  };
}

export function loadClinicianWorkspace(providerEmail) {
  try {
    const raw = localStorage.getItem(storageKey(providerEmail));
    if (!raw) return emptyClinicianWorkspace();
    const parsed = JSON.parse(raw);
    return {
      ...emptyClinicianWorkspace(),
      ...parsed,
      settings: {
        ...DEFAULT_CLINICIAN_SETTINGS,
        ...(parsed.settings || {}),
      },
    };
  } catch {
    return emptyClinicianWorkspace();
  }
}

export function saveClinicianWorkspace(providerEmail, workspace) {
  try {
    localStorage.setItem(storageKey(providerEmail), JSON.stringify(workspace));
    return workspace;
  } catch {
    return workspace;
  }
}

export function getDisposition(workspace, caseId, findingId) {
  return workspace?.dispositions?.[caseId]?.[findingId] || null;
}

export function setDisposition(workspace, caseId, findingId, status) {
  const next = {
    ...workspace,
    dispositions: {
      ...(workspace.dispositions || {}),
      [caseId]: {
        ...(workspace.dispositions?.[caseId] || {}),
        [findingId]: status,
      },
    },
  };
  return next;
}

export function createTask(workspace, task) {
  const entry = {
    id: task.id || `task-${Date.now()}`,
    status: task.status || "open",
    createdAt: task.createdAt || new Date().toISOString(),
    ...task,
  };
  return {
    ...workspace,
    tasks: [entry, ...(workspace.tasks || []).filter((item) => item.id !== entry.id)],
  };
}

export function updateTaskStatus(workspace, taskId, status) {
  return {
    ...workspace,
    tasks: (workspace.tasks || []).map((task) => (
      task.id === taskId ? { ...task, status, updatedAt: new Date().toISOString() } : task
    )),
  };
}

export function createInboxItem(workspace, item) {
  const entry = {
    id: item.id || `inbox-${Date.now()}`,
    read: false,
    createdAt: item.createdAt || new Date().toISOString(),
    ...item,
  };
  return {
    ...workspace,
    inbox: [entry, ...(workspace.inbox || []).filter((row) => row.id !== entry.id)].slice(0, 100),
  };
}

export function markInboxRead(workspace, inboxId) {
  return {
    ...workspace,
    inbox: (workspace.inbox || []).map((item) => (
      item.id === inboxId ? { ...item, read: true } : item
    )),
  };
}

export function removeInboxItem(workspace, inboxId) {
  return {
    ...workspace,
    inbox: (workspace.inbox || []).filter((item) => item.id !== inboxId),
  };
}

export function removeInboxItemsForCases(workspace, caseIds) {
  const ids = new Set((caseIds || []).filter(Boolean));
  if (ids.size === 0) return workspace;
  return {
    ...workspace,
    inbox: (workspace.inbox || []).filter((item) => !ids.has(item.caseId)),
  };
}

export function recordFindingDisposition({
  workspace,
  caseId,
  patientName,
  finding,
  status,
  settings = workspace.settings,
}) {
  let next = setDisposition(workspace, caseId, finding.id, status);
  const title = finding.title || "Clinical finding";
  const body = finding.recommendation || finding.reason || "";

  if (settings?.notifyInboxOnFinding !== false) {
    next = createInboxItem(next, {
      caseId,
      patientName,
      findingId: finding.id,
      type: `finding_${status}`,
      title: `${title} — ${status}`,
      body,
    });
  }

  if (status === "accepted" && settings?.createTaskOnAccept !== false) {
    next = createTask(next, {
      caseId,
      patientName,
      findingId: finding.id,
      title,
      recommendation: body,
      priority: finding.severity || "medium",
      status: "open",
    });
  }

  return next;
}

export function openTasks(workspace) {
  return (workspace.tasks || []).filter((task) => task.status === "open");
}

export function unreadInboxCount(workspace) {
  return (workspace.inbox || []).filter((item) => !item.read).length;
}

export function sortInbox(workspace) {
  return [...(workspace.inbox || [])].sort((a, b) => {
    if (Boolean(a.read) !== Boolean(b.read)) return a.read ? 1 : -1;
    return String(b.createdAt).localeCompare(String(a.createdAt));
  });
}

export function buildPanelAnalytics(completedRows = [], workspace = emptyClinicianWorkspace()) {
  const safeWorkspace = workspace || emptyClinicianWorkspace();
  const immediate = completedRows.filter((row) => row.priorityTier === "immediate").length;
  const high = completedRows.filter((row) => row.priorityTier === "high").length;
  const annualSavings = completedRows.reduce((sum, row) => {
    const monthly = row.caseEntry?.report?.summary?.cost?.estimated_monthly_savings || 0;
    return sum + Number(monthly) * 12;
  }, 0);

  const findingsByCategory = {};
  for (const row of completedRows) {
    const findings = row.caseEntry?.report?.summary?.clinical_findings || [];
    for (const finding of findings) {
      const key = String(finding?.category || "other");
      findingsByCategory[key] = (findingsByCategory[key] || 0) + 1;
    }
  }

  return {
    totalPatients: completedRows.length,
    immediateRisks: immediate,
    highPriorityPatients: high,
    openTasks: openTasks(safeWorkspace).length,
    unreadInbox: unreadInboxCount(safeWorkspace),
    acceptedFindings: Object.values(safeWorkspace.dispositions || {})
      .flatMap((caseMap) => Object.values(caseMap || {}))
      .filter((status) => status === "accepted").length,
    estimatedAnnualSavings: annualSavings > 0 ? Math.round(annualSavings) : null,
    findingsByCategory,
  };
}

export function updateSettings(workspace, patch) {
  return {
    ...workspace,
    settings: {
      ...workspace.settings,
      ...patch,
    },
  };
}
