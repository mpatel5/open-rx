import { useCallback, useEffect, useState } from "react";
import ClinicianNavRail from "../components/clinical/ClinicianNavRail";
import {
  activateKnowledgeSnapshot,
  fetchKnowledgeDashboard,
  fetchKnowledgeRegistry,
  rollbackKnowledgeSnapshot,
} from "../api";
import "../styles/clinical-mission-control.css";

function StatusPill({ active, label }) {
  return (
    <span className={`cmc-km-pill${active ? " cmc-km-pill--active" : ""}`}>
      {label}
    </span>
  );
}

export default function ClinicianGuidelines({ onNavigate }) {
  const [dashboard, setDashboard] = useState(null);
  const [registry, setRegistry] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [actionMessage, setActionMessage] = useState("");

  const refresh = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [dash, reg] = await Promise.all([
        fetchKnowledgeDashboard(),
        fetchKnowledgeRegistry(),
      ]);
      setDashboard(dash);
      setRegistry(reg);
    } catch (err) {
      setError(err.message || "Failed to load knowledge management data.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  async function handleActivate(snapshotId) {
    setActionMessage("");
    try {
      await activateKnowledgeSnapshot(snapshotId);
      setActionMessage(`Activated snapshot ${snapshotId}.`);
      await refresh();
    } catch (err) {
      setError(err.message || "Activation failed.");
    }
  }

  async function handleRollback() {
    setActionMessage("");
    try {
      await rollbackKnowledgeSnapshot();
      setActionMessage("Rolled back active snapshot.");
      await refresh();
    } catch (err) {
      setError(err.message || "Rollback failed.");
    }
  }

  const active = dashboard?.active_snapshot;
  const snapshots = dashboard?.snapshots || [];
  const packages = dashboard?.candidate_packages || [];
  const flags = dashboard?.feature_flags || [];
  const rules = registry?.rules || [];

  return (
    <div className="cmc-shell cmc-shell--panel">
      <ClinicianNavRail
        activeId="guidelines"
        title="Knowledge Management"
        onNavigate={onNavigate}
      />
      <main className="cmc-workspace cmc-panel-home cmc-km">
        <header className="cmc-km-header">
          <div>
            <h1 className="cmc-patient-name">Knowledge Management</h1>
            <p className="muted">
              Governed extraction, review, promotion, activation, and migration registry status.
            </p>
          </div>
          <button type="button" className="cmc-km-refresh" onClick={refresh}>
            Refresh
          </button>
        </header>

        {loading && <p className="muted">Loading knowledge dashboard…</p>}
        {error && <p className="cmc-km-error" role="alert">{error}</p>}
        {actionMessage && <p className="cmc-km-success">{actionMessage}</p>}

        {!loading && dashboard && (
          <>
            <section className="cmc-km-section">
              <h2>Active snapshot</h2>
              <p>
                Active ID: <strong>{active?.active_snapshot_id || "none"}</strong>
                {active?.env_override && (
                  <span className="muted"> (env override: {active.env_override})</span>
                )}
              </p>
              <p className="muted">
                Loaded: {active?.loaded_snapshot_id || "none"} · Criteria: {active?.criterion_count ?? 0}
              </p>
              <div className="cmc-km-actions">
                <button type="button" onClick={handleRollback}>Rollback activation</button>
              </div>
            </section>

            <section className="cmc-km-section">
              <h2>Snapshot history</h2>
              <ul className="cmc-km-list">
                {snapshots.map((item) => (
                  <li key={item.snapshot_id} className="cmc-km-card">
                    <div>
                      <strong>{item.snapshot_id}</strong>
                      <p className="muted">{item.description || item.snapshot_kind}</p>
                      <p className="muted">
                        {item.criterion_count ?? "?"} criteria
                        {item.promoted_at ? ` · promoted ${item.promoted_at}` : ""}
                      </p>
                    </div>
                    <div className="cmc-km-card-actions">
                      <StatusPill active={item.active} label={item.active ? "Active" : "Inactive"} />
                      {!item.active && (
                        <button type="button" onClick={() => handleActivate(item.snapshot_id)}>
                          Activate
                        </button>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            </section>

            <section className="cmc-km-section">
              <h2>Candidate queue</h2>
              {packages.length === 0 ? (
                <p className="muted">No candidate packages on disk yet.</p>
              ) : (
                <ul className="cmc-km-list">
                  {packages.map((pkg) => (
                    <li key={pkg.guideline_id} className="cmc-km-card">
                      <strong>{pkg.guideline_id}</strong>
                      <p className="muted">
                        {pkg.candidate_count} candidates
                        {pkg.promoted ? " · promoted" : " · pending review"}
                      </p>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section className="cmc-km-section">
              <h2>Migration registry</h2>
              <p className="muted">
                Version {registry?.registry_version} · {registry?.rule_count} rules
              </p>
              <ul className="cmc-km-list cmc-km-list--compact">
                {rules.map((rule) => (
                  <li key={rule.rule_id} className="cmc-km-row">
                    <span>{rule.rule_id}</span>
                    <span className="muted">{rule.clinical_domain}</span>
                    <StatusPill
                      active={rule.migration_status === "catalog_retired"}
                      label={rule.migration_status}
                    />
                    <span className="muted">{rule.parity?.status || "—"}</span>
                  </li>
                ))}
              </ul>
            </section>

            <section className="cmc-km-section">
              <h2>Feature flags</h2>
              <ul className="cmc-km-list cmc-km-list--compact">
                {flags.map((flag) => (
                  <li key={flag.name} className="cmc-km-row">
                    <code>{flag.name}</code>
                    <StatusPill active={flag.enabled} label={flag.enabled ? "on" : "off"} />
                    <span className="muted">{flag.description}</span>
                  </li>
                ))}
              </ul>
            </section>
          </>
        )}
      </main>
    </div>
  );
}
