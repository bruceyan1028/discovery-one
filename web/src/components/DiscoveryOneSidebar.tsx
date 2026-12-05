import { useEffect, useRef } from "react";
import { TEXT } from "../content";
import { createEngine } from "../lib/engine";
import { Backdrop } from "./Backdrop";
import { Cursor } from "./Cursor";
import { Sidebar } from "./Sidebar";
import { Tip } from "./Tip";
import s from "./DiscoveryOneSidebar.module.css";

const params = new URLSearchParams(location.search);
const REC = params.has("rec") || location.hash === "#rec";

/** The scripted piece (?demo): the room, the glass sidebar, the rail's tooltip and the cursor, on a 1080 stage */
export function DiscoveryOneSidebar() {
  const stage = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!stage.current) return;
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const e = createEngine(stage.current, { rec: REC, reduced });
    return () => e.dispose();
  }, []);

  return (
    <>
      <div className={s.stage} ref={stage} role="img" aria-label={TEXT.scene}>
        <Backdrop />
        <Sidebar demo />
        <Tip />
        <Cursor />
      </div>
    </>
  );
}
