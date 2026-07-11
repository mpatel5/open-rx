function MedicationTable({ medications }) {
  if (!medications || medications.length === 0) {
    return null;
  }

  return (
    <div className="medication-table">
      <h2>Medication List</h2>

      <table>
        <thead>
          <tr>
            <th>Raw Name</th>
            <th>Generic Name</th>
            <th>Match</th>
            <th>Plan</th>
          </tr>
        </thead>

        <tbody>
          {medications.map((med, index) => (
            <tr key={index}>
              <td>{med.raw_name || "-"}</td>
              <td>{med.generic_name || "-"}</td>
              <td>{med.status || "-"}</td>
              <td>{med.disposition_display || med.disposition || "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default MedicationTable;
