import SummaryCards from "./SummaryCards";
import MedicationTable from "./MedicationTable";
import ActionDashboard from "./ActionDashboard";
import InteractionTable from "./InteractionTable";

function ReportViewer({ report }) {
  if (!report) {
    return null;
  }

  const summary = report.summary;
  const result = report.result;

  return (
    <div className="report-viewer">
      <SummaryCards summary={summary} />

      <ActionDashboard result={result} />

      <InteractionTable result={result} />

      <MedicationTable medications={summary.medications} />

      <details>
        <summary>Raw JSON</summary>
        <pre>{JSON.stringify(report, null, 2)}</pre>
      </details>
    </div>
  );
}

export default ReportViewer;