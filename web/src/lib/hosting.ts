export const isGitHubPages = () => typeof location !== "undefined" && /github\.io$/i.test(location.hostname);
export const publicWorkbench = () => isGitHubPages();
export const hostedWorkbench = () => !isGitHubPages();
