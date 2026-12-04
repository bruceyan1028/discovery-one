import { useState } from "react";
import { exportSharePage } from "../lib/share";
import s from "./Load.module.css";

/** The bottom call to action: share the page as it stands, packed into one HTML file */
export function Load() {
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);

  const share = async () => {
    if (busy) return;
    setBusy(true);
    try {
      await exportSharePage();
      setDone(true);
      setTimeout(() => setDone(false), 1800);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <button className={s.text} data-part="cta" type="button" onClick={share} aria-label="导出当前页面为 HTML">
        <b>{busy ? "正在打包…" : done ? "已下载" : "分享"}</b>
        <span>
          导出当前页面为 <u>HTML</u>
        </span>
      </button>
      <button className={s.plus} data-part="plus" type="button" onClick={share} aria-label="分享当前页面">
        <svg
          width="20"
          height="20"
          viewBox="0 0 20 20"
          fill="none"
          style={{ stroke: "var(--plus)" }}
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <path d="M10 13V3.5M6.4 7.1 10 3.5l3.6 3.6" />
          <path d="M4 11.5v3.4A1.6 1.6 0 0 0 5.6 16.5h8.8a1.6 1.6 0 0 0 1.6-1.6v-3.4" />
        </svg>
      </button>
    </>
  );
}
