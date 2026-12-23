import { useState } from "react";

export function Mark({
  src,
  label,
  className = "",
  fallbackSrc,
}: {
  src?: string;
  label: string;
  className?: string;
  fallbackSrc?: string;
}) {
  const [failed, setFailed] = useState<string[]>([]);
  const current = [src, fallbackSrc].find((url) => url && !failed.includes(url));
  return (
    <span className={`industry-mini-logo ${className}`.trim()}>
      {current ? (
        <img
          src={current}
          alt={`${label} Logo`}
          loading="lazy"
          referrerPolicy="no-referrer"
          onError={() => setFailed((list) => [...list.slice(-1), current])}
        />
      ) : (
        <span className="industry-logo-fallback">
          {label?.slice(0, 2).toUpperCase()}
        </span>
      )}
    </span>
  );
}

export function Tabs<T extends string>({
  items,
  value,
  onChange,
  label,
  className = "industry-tabs",
}: {
  items: [T, string][];
  value: T;
  onChange: (v: T) => void;
  label?: string;
  className?: string;
}) {
  return (
    <div className={className} role="tablist" aria-label={label}>
      {items.map(([key, text]) => (
        <button
          type="button"
          role="tab"
          aria-selected={value === key}
          className={value === key ? "on" : ""}
          onClick={() => onChange(key)}
          key={key}
        >
          {text}
        </button>
      ))}
    </div>
  );
}
