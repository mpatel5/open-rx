export default function PatientInfoRail({ patientInfo }) {
  if (!patientInfo) return null;

  return (
    <aside className="cmc-info-rail no-print" aria-label="Patient chart summary">
      <section className="cmc-info-section">
        <h2 className="cmc-info-heading">Labs</h2>
        {patientInfo.labs?.length ? (
          <ul className="cmc-info-list">
            {patientInfo.labs.map((lab) => (
              <li key={`${lab.name}-${lab.value}`} className="cmc-info-row">
                <span>{lab.name}</span>
                <span className={lab.flagged ? "cmc-info-flagged" : undefined}>{lab.value}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted">No labs documented.</p>
        )}
      </section>

      <section className="cmc-info-section">
        <h2 className="cmc-info-heading">Medications</h2>
        {patientInfo.medications?.length ? (
          <ul className="cmc-info-list">
            {patientInfo.medications.map((med) => (
              <li key={med.name} className="cmc-info-row cmc-info-row--stacked">
                <span>{med.name}</span>
                {med.detail && <span className="cmc-info-detail">{med.detail}</span>}
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted">No medications listed.</p>
        )}
      </section>

      <section className="cmc-info-section">
        <h2 className="cmc-info-heading">Allergies</h2>
        {patientInfo.allergies?.length ? (
          <ul className="cmc-info-list">
            {patientInfo.allergies.map((allergy) => (
              <li key={allergy} className="cmc-info-row">
                <span>{allergy}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted">No known drug allergies.</p>
        )}
      </section>
    </aside>
  );
}
