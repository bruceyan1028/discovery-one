/** The reading edition never contacts a workspace, even on a custom domain. */
export const readingEdition = import.meta.env.MODE === "pages";
export const isGitHubPages = () => readingEdition || !!globalThis.location?.hostname?.endsWith(".github.io");
export const hostedWorkbench = () => !isGitHubPages() &&
  Boolean(globalThis.document?.querySelector('meta[name="workspace-mode"][content="hosted"]'));
export const publicWorkbench = () => isGitHubPages();
