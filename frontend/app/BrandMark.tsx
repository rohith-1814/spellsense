const DEFAULT_SIZE = 44;

export default function BrandMark({ size = DEFAULT_SIZE }: { size?: number }) {
  return (
    <span className="brand-mark" style={{ width: size, height: size }} aria-hidden="true">
      <svg
        className="brand-mark-symbol"
        width={size * 0.68}
        height={size * 0.68}
        viewBox="0 0 32 32"
        fill="none"
        focusable="false"
      >
        <path
          d="M21.7 5.3a9.4 9.4 0 1 0 5 12.4"
          stroke="currentColor"
          strokeWidth="3.2"
          strokeLinecap="round"
        />
        <path
          d="m11.2 16.4 3.3 3.4 8.1-9"
          stroke="currentColor"
          strokeWidth="3.2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <path
          d="M23 5.2h4.1v4.1"
          stroke="currentColor"
          strokeWidth="2.5"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
    </span>
  );
}