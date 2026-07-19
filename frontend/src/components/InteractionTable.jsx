function InteractionTable({ result }) {
  if (!result) {
    return null;
  }

  const interactions = result.interaction_report?.interactions || [];
  const findingsCatalog = result.findings_catalog || {};

  if (interactions.length === 0) {
    return null;
  }

  return (
    <div className="interaction-table">
      <h2>Drug Interactions</h2>

      <table>
        <thead>
          <tr>
            <th>Drug Pair</th>
            <th>Severity</th>
            <th>Clinical Reason</th>
            <th>Recommendation</th>
          </tr>
        </thead>

        <tbody>
          {interactions.map((interaction, index) => {
            const finding = findingsCatalog[interaction.finding_ref] || {};

            return (
              <tr key={index}>
                <td>{interaction.pair_label || "-"}</td>
                <td>
                  <span className={`severity ${finding.severity || "unknown"}`}>
                    {finding.severity || "unknown"}
                  </span>
                </td>
                <td>{finding.clinical_reason || "-"}</td>
                <td>{finding.recommendation || "-"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export default InteractionTable;