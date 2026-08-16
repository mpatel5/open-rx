import { formatCurrency } from "../../lib/clinicalMissionControl";

export default function MetricStrip({ metrics, findings = [] }) {
  if (!metrics) return null;

  const urgentIds = findings
    .filter((finding) => finding.severity === "high")
    .map((finding) => finding.rank)
    .join(", ") || "—";
  const optimizationIds = findings
    .filter((finding) => finding.kind === "optimization" || finding.kind === "cost")
    .map((finding) => finding.rank)
    .join(", ") || "—";
  const preventableIds = findings
    .filter((finding) => finding.hasPreventableRisk)
    .map((finding) => finding.rank)
    .join(", ") || "—";

  return (
    <section className="cmc-metric-strip" aria-label="Clinical metrics">
      <MetricCard
        label="Urgent findings"
        value={metrics.urgentFindings}
        trace={`Priorities #${urgentIds}`}
      />
      <MetricCard
        label="Optimization opportunities"
        value={metrics.optimizationOpportunities}
        trace={`Priorities #${optimizationIds}`}
      />
      <MetricCard
        label="Preventable risks"
        value={metrics.preventableRisks}
        trace={`Priorities #${preventableIds}`}
      />
      <MetricCard
        label="Est. annual savings"
        value={formatCurrency(metrics.estimatedAnnualSavings)}
        trace={metrics.estimatedAnnualSavings != null ? "From cost review" : "No savings modeled"}
      />
    </section>
  );
}

function MetricCard({ label, value, trace }) {
  return (
    <article className="cmc-metric-card">
      <p className="cmc-metric-label">{label}</p>
      <p className="cmc-metric-value">{value}</p>
      <p className="cmc-metric-trace">{trace}</p>
    </article>
  );
}
