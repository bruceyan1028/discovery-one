import assert from "node:assert/strict";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { runnerImport } from "vite";

const { module: { clock, cueAt, PodcastPlayer } } = await runnerImport(
  fileURLToPath(new URL("../src/lib/podcast.ts", import.meta.url)), { configFile: false },
);

test("hour-long episodes, sub-second timestamps and silent gaps", () => {
  assert.equal(clock(3999.82), "01:06:39");
  assert.equal(clock(-1), "00:00");
  const rows = [{ at: 2.125, end: 3 }, { at: 4, end: 5.9 }, { at: 6 }];
  assert.deepEqual([0, 2.125, 2.999, 3, 4.5, 5.9, 6, 100].map((time) => cueAt(rows, time)),
    [-1, 0, 0, -1, 1, -1, 2, 2]);
  assert.equal(cueAt([], 0), -1);
});

test("metadata, errors, end and late events from the previous episode", (t) => {
  const previous = globalThis.Audio;
  t.after(() => { if (previous) globalThis.Audio = previous; else delete globalThis.Audio; });
  const audio = [];
  globalThis.Audio = class extends EventTarget {
    paused = true;
    readyState = 0;
    duration = 75;
    currentTime = 0;
    constructor() { super(); audio.push(this); }
    emit(name) { this.dispatchEvent(new Event(name)); }
    async play() { this.paused = false; this.emit("play"); this.emit("playing"); }
    pause() { this.paused = true; this.emit("pause"); }
    removeAttribute() {}
    load() {}
  };
  const a = { id: "a", title: "A", show: "show", src: "/a.mp3", duration: 0 };
  const b = { ...a, id: "b", src: "/b.mp3" };
  const player = new PodcastPlayer();
  player.seek(a, 5.5, true);
  assert.equal(player.snapshot().time, 5.5);
  audio[0].emit("timeupdate");
  audio[0].readyState = 1;
  audio[0].emit("loadedmetadata");
  assert.equal(audio[0].currentTime, 5.5);
  assert.equal(player.snapshot().duration, 75);
  player.setRate(a.show, 1.5);
  assert.equal(audio[0].playbackRate, 1.5);
  player.seek(a, 100);
  assert.equal(audio[0].currentTime, 75);
  player.toggle(b);
  assert.equal(audio[0].paused, true);
  audio[0].emit("error");
  audio[0].emit("ended");
  assert.equal(player.snapshot().playing, true);
  assert.equal(player.snapshot().error, "");
  audio[1].emit("error");
  assert.ok(player.snapshot().error);
  player.toggle(b);
  assert.equal(audio.length, 3);
  audio[2].emit("ended");
  assert.equal(player.snapshot().time, 0);
  assert.equal(player.snapshot().playing, false);
  player.close();
  assert.equal(player.snapshot().episode, null);
});
