import assert from "node:assert/strict";
import { after, test } from "node:test";
import { fileURLToPath } from "node:url";
import { createServer } from "vite";

const vite = await createServer({
  root: fileURLToPath(new URL("../", import.meta.url)),
  configFile: false,
  envDir: false,
  server: { middlewareMode: true, hmr: false, ws: false, watch: null },
});
after(() => vite.close());
const { CopilotResize } = await vite.ssrLoadModule("/src/components/CopilotResize.tsx");

function setup(t, saved) {
  const viewport = Object.assign(new EventTarget(), { innerWidth: 1250 });
  const values = new Map();
  const attributes = new Map();
  const handle = Object.assign(new EventTarget(), {
    setPointerCapture(id) { this.captured = id; },
    setAttribute: (key, value) => attributes.set(key, value),
    parentElement: {
      style: {
        setProperty: (key, value) => values.set(key, value),
        removeProperty: (key) => values.delete(key),
      },
      getBoundingClientRect: () => ({ width: parseFloat(width()) || 400 }),
    },
  });
  const width = () => values.get("--copilot-width");
  const storage = {
    getItem: () => saved ?? null,
    setItem: (_, value) => { saved = value; },
    removeItem: () => { saved = null; },
  };
  for (const [key, value] of [["localStorage", storage], ["window", viewport]]) {
    const before = Object.getOwnPropertyDescriptor(globalThis, key);
    Object.defineProperty(globalThis, key, { value, configurable: true });
    t.after(() => {
      if (before) Object.defineProperty(globalThis, key, before);
      else delete globalThis[key];
    });
  }
  const { props } = CopilotResize();
  assert.equal(props.role, "separator");
  assert.equal(props["aria-orientation"], "vertical");
  assert.equal(props.tabIndex, 0);
  const detach = props.ref(handle);
  const fire = (type, extra = {}) => handle.dispatchEvent(Object.assign(new Event(type), extra));
  const pointer = (type, clientX, pointerId = 1) => fire(type, { clientX, pointerId, isPrimary: true, button: 0 });
  const resize = (px) => {
    viewport.innerWidth = px;
    viewport.dispatchEvent(new Event("resize"));
  };
  return { width, fire, pointer, attributes, resize, saved: () => saved, detach, handle };
}

test("leftward drag expands the right dock, captures one pointer, and saves only on release", (t) => {
  const c = setup(t);
  c.pointer("pointerdown", 800);
  assert.equal(c.handle.captured, 1);
  c.pointer("pointermove", 650, 2);
  assert.equal(c.width(), undefined);
  c.pointer("pointermove", 650);
  assert.equal(c.width(), "550px");
  assert.equal(c.attributes.get("aria-valuenow"), "550");
  assert.equal(c.saved(), undefined);
  c.pointer("pointerup", 650);
  assert.equal(c.saved(), "550");
  c.pointer("pointerdown", 650);
  c.pointer("pointermove", 990);
  assert.equal(c.width(), "340px");
  c.pointer("lostpointercapture", 990);
  assert.equal(c.width(), "550px");
  c.fire("dblclick");
  assert.equal(c.width(), undefined);
  assert.equal(c.saved(), null);
  c.detach();
});

test("narrow viewports release the reader space without overwriting the preference", (t) => {
  const c = setup(t, "571");
  assert.equal(c.width(), "571px");
  c.resize(1024);
  assert.equal(c.width(), "374px");
  assert.equal(c.attributes.get("aria-valuemax"), "374");
  c.resize(990);
  assert.equal(c.width(), undefined);
  c.resize(1500);
  assert.equal(c.width(), "571px");
  c.detach();
  c.resize(1400);
  assert.equal(c.width(), undefined);
});

test("keyboard adjustments honor both limits and Enter clears an override", (t) => {
  const c = setup(t, "invalid");
  assert.equal(c.width(), undefined);
  for (const [key, expected] of [
    ["ArrowLeft", "416px"], ["ArrowRight", "400px"], ["Home", "340px"], ["ArrowRight", "340px"],
    ["End", "600px"], ["ArrowLeft", "600px"], ["Enter", undefined],
  ]) {
    c.fire("keydown", { key });
    assert.equal(c.width(), expected);
  }
  c.detach();
});
