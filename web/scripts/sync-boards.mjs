// Static builds use the same board projection, scores and local marks as the workbench.
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
const root = fileURLToPath(new URL("../../", import.meta.url));
execFileSync(process.env.PYTHON || "python3", ["-m", "scripts.export_board_assets", "web/public"], {
  cwd: root, stdio: "inherit",
});
