export default function OpenRxMark({ className = "", title = null }) {
  return (
    <svg
      className={className}
      viewBox="0 0 64 64"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      role={title ? "img" : undefined}
      aria-hidden={title ? undefined : "true"}
    >
      {title && <title>{title}</title>}
      <path
        d="M52 42A24 24 0 1 0 35 56"
        stroke="currentColor"
        strokeWidth="5.5"
        strokeLinecap="round"
      />
      <path
        d="M23 44V21H27C31.3 21 33.5 23.1 33.5 26.5C33.5 30.1 31.2 32 27 32H23M23 32L47 52M38 36L31 44"
        stroke="currentColor"
        strokeWidth="5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
