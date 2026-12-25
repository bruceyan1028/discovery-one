import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { DiscoveryOneApp } from "./components/DiscoveryOneApp";
import { authenticate } from "./lib/account";
import { isGitHubPages } from "./lib/hosting";
import "./styles/tokens.css";
import "./styles/global.css";
import "./lib/theme";

const root = createRoot(document.getElementById("root")!);
function failed() {
  root.render(<main role="alert">飞书账号验证失败。<a href="/login.html">返回登录</a></main>);
}
async function start() {
  if (isGitHubPages()) {
    root.render(<StrictMode><DiscoveryOneApp /></StrictMode>);
    return;
  }
  if (!await authenticate()) return;
  const back = sessionStorage.getItem("d1:route");
  sessionStorage.removeItem("d1:route");
  if (!location.hash && back && /^#\/[a-z0-9_-]+$/i.test(back)) location.hash = back;
  const check = () => { void authenticate().catch(failed); };
  window.addEventListener("focus", check);
  window.addEventListener("pageshow", (event) => { if (event.persisted) check(); });
  window.addEventListener("storage", (event) => {
    if (event.key === "d1:logout") location.replace("/login.html");
  });
  root.render(<StrictMode><DiscoveryOneApp /></StrictMode>);
}
void start().catch(failed);
