import "../../styles/clinical-mission-control.css";
import ClinicianNavRail from "./ClinicianNavRail";

export default function ClinicianReviewShell({
  title = "Clinical Mission Control",
  activeId = "patients",
  onNavigate,
  footerAction = null,
  children,
}) {
  return (
    <div className="cmc-shell cmc-shell--panel">
      <ClinicianNavRail
        activeId={activeId}
        title={title}
        onNavigate={onNavigate}
        footerAction={footerAction}
      />
      <main className="cmc-workspace cmc-workspace--review">
        {children}
      </main>
    </div>
  );
}
