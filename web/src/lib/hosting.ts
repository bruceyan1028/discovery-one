/** GitHub project sites have only the files under the repository path.
 * Root-relative API calls there hit the account's site, usually a 404 page. */
export const isGitHubPages = () => globalThis.location?.hostname.endsWith(".github.io") ?? false;

export const devHost = "https://discovery-one-dev.modelbest.co";
export const hostedWorkbench = () => globalThis.location?.origin === devHost;
export const publicWorkbench = () =>
  globalThis.location?.origin === "https://bruceyan1028.github.io" &&
  globalThis.location.pathname.startsWith("/discovery-one/");
