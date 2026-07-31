export default function PatientInfoRail({ patientInfo }) {
  if (!patientInfo) return null;

  return (
    <aside className="cmc-info-rail no-print" aria-label="Patient chart summary">
      <section className="cmc-info-section">
        <h2 className="cmc-info-heading">Current medications</h2>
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

      <section className="cmc-info-section">
        <h2 className="cmc-info-heading">Problems</h2>
        {patientInfo.conditions?.length ? (
          <ul className="cmc-info-list">
            {patientInfo.conditions.map((condition) => (
              <li key={condition} className="cmc-info-row">
                <span>{condition}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted">No problems documented.</p>
        )}
      </section>

      <section className="cmc-info-section">
        <h2 className="cmc-info-heading">Recent labs</h2>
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
        <h2 className="cmc-info-heading">Renal function</h2>
        <p>{patientInfo.renalStatus || "Not documented"}</p>
      </section>

      <section className="cmc-info-section">
        <h2 className="cmc-info-heading">Hepatic status</h2>
        <p>{patientInfo.hepaticStatus || "Not documented"}</p>
      </section>

      <section className="cmc-info-section">
        <h2 className="cmc-info-heading">Pregnancy status</h2>
        <p>{patientInfo.pregnancyStatus || "Not documented"}</p>
      </section>

      {patientInfo.insurance && (
        <section className="cmc-info-section">
          <h2 className="cmc-info-heading">Insurance</h2>
          <p>{patientInfo.insurance}</p>
        </section>
      )}

      {patientInfo.pharmacy && (
        <section className="cmc-info-section">
          <h2 className="cmc-info-heading">Preferred pharmacy</h2>
          <p>{patientInfo.pharmacy}</p>
        </section>
      )}
    </aside>
  );
}
