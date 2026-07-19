function riskCard(risk) {
  if (!risk) {
    return { value: "N/A", note: null, tone: null };
  }
  if (risk.status === "indeterminate") {
    return {
      value: "Unable to determine",
      note: `Estimate on available data: ${risk.estimated_from_available_data ?? "N/A"}`,
      tone: "indeterminate",
    };
  }
  if (risk.status === "provisional") {
    return {
      value: risk.display ?? "N/A",
      note: "Provisional — record is incomplete",
      tone: "provisional",
    };
  }
  return { value: risk.display ?? "N/A", note: null, tone: null };
}

function SummaryCards({ summary }) {
  if (!summary) {
    return null;
  }

  const risk = riskCard(summary.risk);
  const mos = summary.mos || {};
  const completeness = summary.data_quality?.completeness_pct;

  return (
    <div className="summary-grid">
      <SummaryCard
        title="Patient"
        value={summary.patient?.name ?? "Unknown"}
      />

      <SummaryCard
        title="Age"
        value={summary.patient?.age ?? "N/A"}
      />

      <SummaryCard
        title="Medications"
        value={summary.medication_count ?? "N/A"}
      />

      <SummaryCard
        title="Clinical Risk"
        value={risk.value}
        note={risk.note}
        tone={risk.tone}
      />

      <SummaryCard
        title="MOS"
        value={mos.current ?? "N/A"}
        note={
          mos.provisional
            ? `Provisional · confidence ${mos.confidence ?? "unknown"}`
            : null
        }
        tone={mos.provisional ? "provisional" : null}
      />

      <SummaryCard
        title="Recommended"
        value={mos.recommended ?? "N/A"}
      />

      <SummaryCard
        title="Data Completeness"
        value={completeness != null ? `${completeness}%` : "N/A"}
        note={
          summary.data_quality?.critical_labs_missing
            ? "Critical labs missing"
            : null
        }
        tone={summary.data_quality?.critical_labs_missing ? "indeterminate" : null}
      />

      <SummaryCard
        title="eGFR"
        value={summary.patient?.labs?.egfr ?? "N/A"}
      />
    </div>
  );
}

function SummaryCard({ title, value, note, tone }) {
  return (
    <div className={`summary-card${tone ? ` summary-card--${tone}` : ""}`}>
      <p>{title}</p>
      <h3>{value}</h3>
      {note && <p className="summary-note">{note}</p>}
    </div>
  );
}

export default SummaryCards;
