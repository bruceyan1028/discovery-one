import s from "./CopilotResize.module.css";

const key = "discovery-one.copilot-width.v1";
const cssWidth = "--copilot-width";
const min = 340;
const max = () => Math.max(min, Math.min(600, window.innerWidth - 650));
const clamp = (px: number) => Math.max(min, Math.min(max(), Math.round(px)));

function savedWidth() {
  try {
    const width = Number(localStorage.getItem(key));
    if (Number.isInteger(width) && width >= min && width <= 600) return width;
  } catch {
    // The handle also works when browser storage is disabled.
  }
  return null;
}

// A stable callback ref keeps pointer updates local to the separator and its panel.
function attach(handle: HTMLDivElement | null) {
  const panel = handle?.parentElement;
  if (!handle || !panel) return;

  let preferred = savedWidth();
  let drag: { id: number; x: number; width: number } | null = null;
  const listeners = new AbortController();
  const options = { signal: listeners.signal };

  const apply = (width: number | null) => {
    const custom = width !== null && window.innerWidth >= 1024 ? clamp(width) : null;
    if (custom === null) panel.style.removeProperty(cssWidth);
    else panel.style.setProperty(cssWidth, custom + "px");
    const actual = custom ?? clamp(panel.getBoundingClientRect().width);
    handle.setAttribute("aria-valuemax", String(max()));
    handle.setAttribute("aria-valuenow", String(actual));
    handle.setAttribute("aria-valuetext", actual + " 像素");
  };

  function commit(width: number | null) {
    preferred = width === null ? null : clamp(width);
    apply(preferred);
    try {
      if (preferred === null) localStorage.removeItem(key);
      else localStorage.setItem(key, String(preferred));
    } catch {
      // Keep the current width for this session.
    }
  }

  handle.addEventListener("pointerdown", (event) => {
    if (!event.isPrimary || event.button !== 0 || drag) return;
    event.stopPropagation();
    handle.setPointerCapture(event.pointerId);
    drag = { id: event.pointerId, x: event.clientX, width: panel.getBoundingClientRect().width };
  }, options);
  handle.addEventListener("pointermove", (event) => {
    if (drag?.id === event.pointerId) apply(drag.width + drag.x - event.clientX);
  }, options);
  handle.addEventListener("pointerup", (event) => {
    if (drag?.id !== event.pointerId) return;
    if (drag.x !== event.clientX) commit(drag.width + drag.x - event.clientX);
    else apply(preferred);
    drag = null;
  }, options);
  // Pointer capture ends on cancel as well as on release. Only a completed drag persists.
  const cancel = (event: PointerEvent) => {
    if (drag?.id !== event.pointerId) return;
    drag = null;
    apply(preferred);
  };
  handle.addEventListener("pointercancel", cancel, options);
  handle.addEventListener("lostpointercapture", cancel, options);
  handle.addEventListener("dblclick", () => commit(null), options);
  handle.addEventListener("keydown", (event) => {
    if (event.altKey || event.ctrlKey || event.metaKey || drag) return;
    const width = panel.getBoundingClientRect().width;
    switch (event.key) {
      case "ArrowLeft": commit(width + 16); break;
      case "ArrowRight": commit(width - 16); break;
      case "Home": commit(min); break;
      case "End": commit(max()); break;
      case "Enter": commit(null); break;
      default: return;
    }
    event.stopPropagation();
    event.preventDefault();
  }, options);
  window.addEventListener("resize", () => apply(preferred), options);
  apply(preferred);
  return () => {
    listeners.abort();
    panel.style.removeProperty(cssWidth);
  };
}

export function CopilotResize() {
  return (
    <div
      ref={attach}
      className={s.handle}
      role="separator"
      aria-label="调整 Copilot 宽度"
      aria-orientation="vertical"
      aria-valuemin={min}
      aria-valuemax={600}
      aria-valuenow={min}
      title="拖动或按左右方向键调整宽度，双击或按回车恢复默认宽度"
      tabIndex={0}
    />
  );
}
