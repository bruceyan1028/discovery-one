/** GitHub project sites have only the files under the repository path.
 * Root-relative API calls there hit the account's site, usually a 404 page. */
export const isGitHubPages = () => globalThis.location?.hostname.endsWith(".github.io") ?? false;
