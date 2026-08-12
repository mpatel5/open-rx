import { useEffect, useRef, useState } from "react";

export const SEARCH_DEBOUNCE_MS = 180;

/** Debounced typeahead input with a suggestion listbox, scoped to one card. */
export function CardSearchInput({
  placeholder,
  ariaLabel,
  disabled,
  fetchSuggestions,
  renderLabel,
  onPick,
  emptyAction,
}) {
  const [query, setQuery] = useState("");
  const [options, setOptions] = useState([]);
  const [active, setActive] = useState(0);
  const timerRef = useRef(null);
  const requestRef = useRef(0);

  useEffect(() => () => {
    if (timerRef.current) clearTimeout(timerRef.current);
  }, []);

  function update(next) {
    setQuery(next);
    setActive(0);
    if (timerRef.current) clearTimeout(timerRef.current);
    const token = next.trim();
    if (!token) {
      setOptions([]);
      return;
    }
    const requestId = ++requestRef.current;
    timerRef.current = setTimeout(async () => {
      try {
        const rows = await fetchSuggestions(token);
        if (requestId !== requestRef.current) return;
        setOptions(rows || []);
        setActive(0);
      } catch {
        if (requestId === requestRef.current) setOptions([]);
      }
    }, SEARCH_DEBOUNCE_MS);
  }

  function pick(item) {
    onPick(item, query);
    setQuery("");
    setOptions([]);
    setActive(0);
  }

  return (
    <div className="intake-search">
      <input
        type="text"
        value={query}
        placeholder={placeholder}
        aria-label={ariaLabel}
        autoComplete="off"
        disabled={disabled}
        onChange={(e) => update(e.target.value)}
        onKeyDown={(e) => {
          if (!options.length) return;
          if (e.key === "ArrowDown") {
            e.preventDefault();
            setActive((i) => (i + 1) % options.length);
          } else if (e.key === "ArrowUp") {
            e.preventDefault();
            setActive((i) => (i - 1 + options.length) % options.length);
          } else if (e.key === "Enter" || e.key === "Tab") {
            e.preventDefault();
            if (options[active]) pick(options[active]);
          } else if (e.key === "Escape") {
            setOptions([]);
          }
        }}
      />
      {options.length > 0 && (
        <div className="intake-search-options" role="listbox" aria-label={ariaLabel}>
          {options.map((item, index) => {
            const label = renderLabel(item);
            return (
              <button
                key={`${label}::${index}`}
                type="button"
                role="option"
                aria-selected={index === active}
                className={
                  index === active
                    ? "intake-search-option intake-search-option--active"
                    : "intake-search-option"
                }
                onMouseDown={(event) => {
                  event.preventDefault();
                  pick(item);
                }}
              >
                {label}
              </button>
            );
          })}
        </div>
      )}
      {emptyAction && query.trim() && (
        <button
          type="button"
          className="intake-inline-action"
          disabled={disabled}
          onClick={() => {
            emptyAction.onSave(query.trim());
            setQuery("");
            setOptions([]);
          }}
        >
          {emptyAction.label}
        </button>
      )}
    </div>
  );
}

export function CardFrame({
  step,
  title,
  hint,
  status,
  summary,
  onEdit,
  disabled,
  children,
  expanded = null,
  onToggleExpand = null,
}) {
  const complete = status === "complete";
  const pending = status === "pending";
  const isExpanded = expanded == null
    ? status === "active" || (complete && !summary)
    : Boolean(expanded);
  const canToggle = typeof onToggleExpand === "function" && (complete || pending);

  return (
    <section className={`intake-card intake-card--${status}${isExpanded ? " intake-card--open" : ""}`} data-status={status}>
      <header className="intake-card-head">
        <span
          className="intake-card-step"
          aria-hidden="true"
          data-current={status === "active" ? "true" : undefined}
        >
          {complete ? "✓" : step}
        </span>
        <div className="intake-card-heading">
          {canToggle ? (
            <button
              type="button"
              className="intake-card-toggle"
              aria-expanded={isExpanded}
              onClick={onToggleExpand}
            >
              <h3 className="intake-card-title">{title}</h3>
            </button>
          ) : (
            <h3 className="intake-card-title">{title}</h3>
          )}
          {!complete && !pending && hint && <p className="intake-card-hint">{hint}</p>}
          {pending && !isExpanded && <p className="intake-card-hint">Up next</p>}
        </div>
        {complete && onEdit && (
          <button
            type="button"
            className="intake-card-edit"
            disabled={disabled}
            aria-label={`Edit ${title}`}
            onClick={onEdit}
          >
            Edit
          </button>
        )}
      </header>
      {complete && !isExpanded ? (
        summary ? <div className="intake-card-summary">{summary}</div> : null
      ) : pending && !isExpanded ? (
        null
      ) : (
        <div className="intake-card-body">
          {complete && summary ? <div className="intake-card-summary">{summary}</div> : null}
          {!complete && children}
          {complete && children}
        </div>
      )}
    </section>
  );
}

export function OptionButtons({ prompt, options, onPick, disabled, selected = [] }) {
  return (
    <div className="intake-choice-block">
      {prompt ? <p className="intake-current-q">{prompt}</p> : null}
      <div className="intake-options" role="group">
        {options.map((option) => {
          const label = typeof option === "string" ? option : option.label;
          const key = typeof option === "string" ? option : option.id || option.label;
          const isSelected = selected.includes(label);
          return (
            <button
              key={key}
              type="button"
              className={
                isSelected
                  ? "intake-option intake-option--selected"
                  : "intake-option"
              }
              disabled={disabled}
              aria-pressed={isSelected}
              onClick={() => onPick(option)}
            >
              {label}
            </button>
          );
        })}
      </div>
    </div>
  );
}
