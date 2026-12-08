import { CHANNELS, type Channel } from "../channels";
import { NAV, TEXT } from "../content";
import { ChannelIcon } from "./ChannelIcon";
import { Nav } from "./Nav";
import { Queue, type PipelineStats } from "./Queue";
import { Top } from "./Top";
import s from "./Sidebar.module.css";

/** A strip of 30 film perforations */
function Perforations() {
  return (
    <div>
      <div className={s.perf} data-part="perf">
        {Array.from({ length: 30 }, (_, i) => (
          <i key={i} style={{ left: i * 10 + "px" }} />
        ))}
      </div>
    </div>
  );
}

/** The glass sidebar (its width and x set by the frame) and everything in it, in paint order */
export function Sidebar({
  demo = false,
  channels = CHANNELS,
  pipeline,
}: {
  demo?: boolean;
  /** the subscribed channels only: the fold lists what the boards will actually show */
  channels?: Channel[];
  /** live snapshot figures for the pipeline card */
  pipeline?: PipelineStats | null;
}) {
  // the app boards are kept out of the scripted demo
  const rows = demo ? NAV.filter((r) => !r.appOnly) : NAV;
  return (
    <div className={s.side} data-part="side">
      <div className={s.clip}>
        <div className={s.rim} />
        <Top />
        <Perforations />
        <Perforations />
        {/* the menu head's words are gone; the node stays so the layout engine keeps its anchors */}
        <div className={s.head} data-part="menuHead" aria-hidden />
        <div className={s.head} data-part="queueHead">
          {TEXT.queue}
          <b>{TEXT.queueCount}</b>
          <span className={s.note} data-part="queueNote">
            {TEXT.queueNote}
          </span>
        </div>
        <Nav rows={rows} />
        {/* 频道's themes: the branch line and the rows (the engine places and fades them) */}
        <div className={s.subTree} data-part="chtree" />
        {channels.map((c) => (
          <div className={s.subRow} data-part="chsub" data-id={c.id} data-label={c.label} key={c.id}>
            <ChannelIcon id={c.id} className={s.subIcon} />
            <div className={s.subLabel}>{c.label}</div>
            <div className={s.subCount}>{c.items.length}</div>
          </div>
        ))}
        <Queue stats={pipeline} />
        <div className={s.bar} data-part="bar" />
      </div>
    </div>
  );
}
