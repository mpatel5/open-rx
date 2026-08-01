export default function UspstfHtmlContent({ html, className = "uspstf-html-content" }) {
  if (!html) return null;
  return (
    <div
      className={className}
      dangerouslySetInnerHTML={{ __html: html }}
    />
  );
}
