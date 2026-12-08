/** The faces the sidebar uses: Host Grotesk 400 and 500 */
const FACES = ["400 14px 'Host Grotesk'", "500 14px 'Host Grotesk'"];
const WAIT_AT_MOST = 3000; // ms: a slow or blocked font doesn't hold the piece back for longer

/** Resolves once the faces are in, or after 3 s, or at once if they fail to load */
export function fontsIn(): Promise<void> {
  return Promise.race([
    Promise.all(FACES.map((face) => document.fonts.load(face))),
    new Promise((done) => setTimeout(done, WAIT_AT_MOST)),
  ]).then(
    () => undefined,
    () => undefined,
  );
}
