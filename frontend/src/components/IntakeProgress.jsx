import FormProgressBar from "./FormProgressBar";

function IntakeProgress({
  title = "Your intake",
  label,
  current,
  total,
  percent = 0,
  detail = null,
}) {
  const safeTotal = Math.max(1, Number(total) || 1);
  const safeCurrent = Math.min(Math.max(1, Number(current) || 1), safeTotal);
  const countDetail = detail || `Step ${safeCurrent} of ${safeTotal}`;

  return (
    <FormProgressBar
      title={title}
      phaseLabel={label}
      percent={percent}
      detail={countDetail}
    />
  );
}

export default IntakeProgress;
