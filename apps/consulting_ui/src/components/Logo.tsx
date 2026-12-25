/** Primary logo of the brand guideline, as on bridging-data.com. The font size sets its size. */
export default function Logo({ className = "" }: { className?: string }) {
  return (
    <span className={`inline-flex flex-col items-start font-display font-extrabold uppercase leading-[0.93] ${className}`}>
      <svg viewBox="0 0 240 149" className="mb-[0.26em] h-[1.22em] w-auto" aria-hidden="true" fill="currentColor">
        <rect width="240" height="34" />
        <path d="M0 149A120 120 0 0 1 240 149H208A88 88 0 0 0 32 149Z" />
      </svg>
      <span>Bridging</span>
      <span>Data</span>
    </span>
  );
}
