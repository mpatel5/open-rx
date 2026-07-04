function SummaryCards({ summary }) {
  if (!summary) {
    return null;
  }

  return (
    <div className="summary-grid">
      <SummaryCard
        title="Patient"
        value={summary.patient?.name || "Unknown"}
      />

      <SummaryCard
        title="Age"
        value={summary.patient?.age || "N/A"}
      />

      <SummaryCard
        title="Medications"
        value={summary.medication_count}
      />

      <SummaryCard
        title="Risk"
        value={summary.mos?.risk_level || "N/A"}
      />

      <SummaryCard
        title="MOS"
        value={summary.mos?.current || "N/A"}
      />

      <SummaryCard
        title="Recommended"
        value={summary.mos?.recommended || "N/A"}
      />

      <SummaryCard
        title="eGFR"
        value={summary.patient?.labs?.egfr || "N/A"}
      />

      <SummaryCard
        title="Potassium"
        value={summary.patient?.labs?.potassium || "N/A"}
      />
    </div>
  );
}

function SummaryCard({ title, value }) {
  return (
    <div className="summary-card">
      <p>{title}</p>
      <h3>{value}</h3>
    </div>
  );
}

export default SummaryCards;