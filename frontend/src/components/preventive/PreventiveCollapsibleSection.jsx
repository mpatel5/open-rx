import { useId } from "react";

/**
 * Collapsible report section — mirrors the Mission Control finding toggle pattern
 * (button + hidden panel) used in PriorityFinding.
 */
export default function PreventiveCollapsibleSection({
  className = "",
  headingClassName = "",
  toggleClassName = "uspstf-collapsible-toggle",
  panelClassName = "uspstf-collapsible-panel",
  title,
  summary = null,
  preview = null,
  expanded,
  onToggle,
  children,
  HeadingTag = "h2",
}) {
  const headingId = useId();
  const panelId = useId();

  return (
    <section className={className} aria-labelledby={headingId}>
      <HeadingTag className={headingClassName || "uspstf-collapsible-heading"}>
        <button
          type="button"
          id={headingId}
          className={toggleClassName}
          aria-expanded={expanded}
          aria-controls={panelId}
          onClick={onToggle}
        >
          <span className="uspstf-collapsible-chevron" aria-hidden="true" />
          <span className="uspstf-collapsible-label">
            <span className="uspstf-collapsible-title">{title}</span>
            {summary ? (
              <span className="uspstf-collapsible-summary muted">{summary}</span>
            ) : null}
          </span>
        </button>
      </HeadingTag>

      {!expanded && preview ? (
        <p className="uspstf-collapsible-preview muted">{preview}</p>
      ) : null}

      <div
        id={panelId}
        className={panelClassName}
        hidden={!expanded}
        role="region"
        aria-labelledby={headingId}
      >
        {children}
      </div>
    </section>
  );
}
