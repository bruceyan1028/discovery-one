import { useEffect, useState, type ReactNode } from "react";
import { getMode, setMode, type Mode } from "../lib/theme";
import s from "./Top.module.css";

const icon = (d: ReactNode) => (
  <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
    {d}
  </svg>
);

const ITEMS: { id: Mode; label: string; glyph: ReactNode }[] = [
  {
    id: "light",
    label: "浅色模式",
    glyph: icon(
      <>
        <circle cx="10" cy="10" r="3.4" />
        <path d="M10 2.6v1.9M10 15.5v1.9M2.6 10h1.9M15.5 10h1.9M4.8 4.8l1.3 1.3M13.9 13.9l1.3 1.3M15.2 4.8l-1.3 1.3M6.1 13.9l-1.3 1.3" />
      </>,
    ),
  },
  {
    id: "dark",
    label: "深色模式",
    glyph: icon(<path d="M16.2 11.8A6.6 6.6 0 1 1 8.2 3.8a6.8 6.8 0 0 0 8 8z" />),
  },
  {
    id: "system",
    label: "随系统",
    glyph: icon(
      <>
        <circle cx="10" cy="10" r="6.4" />
        <path d="M10 3.6a6.4 6.4 0 0 1 0 12.8z" fill="currentColor" stroke="none" />
      </>,
    ),
  },
];

/** The three theme buttons that took the place of the window lights: light, dark, system */
export function ThemeSwitch() {
  const [mode, setLocal] = useState<Mode>(() => getMode());

  useEffect(() => {
    const sync = () => setLocal(getMode());
    addEventListener("discovery-one-theme", sync);
    return () => removeEventListener("discovery-one-theme", sync);
  }, []);

  return (
    <>
      {ITEMS.map((it) => (
        <button
          key={it.id}
          type="button"
          data-part="light"
          className={mode === it.id ? `${s.light} ${s.lightOn}` : s.light}
          aria-label={it.label}
          aria-pressed={mode === it.id}
          title={it.label}
          onClick={() => setMode(it.id)}
        >
          {it.glyph}
        </button>
      ))}
    </>
  );
}
