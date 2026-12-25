import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { DiscoveryOneApp } from "./components/DiscoveryOneApp";
import { DiscoveryOneSidebar } from "./components/DiscoveryOneSidebar";
import "./styles/tokens.css";
import "./styles/global.css";
import "./lib/theme";

if (import.meta.env.MODE === "pages" && location.hash && location.hash !== "#/ai") history.replaceState(null, "", location.pathname);
const params = new URLSearchParams(location.search);
const DEMO = import.meta.env.MODE !== "pages" && (params.has("demo") || params.has("rec") || location.hash === "#rec");
createRoot(document.getElementById("root")!).render(
  <StrictMode>{DEMO ? <DiscoveryOneSidebar /> : <DiscoveryOneApp />}</StrictMode>,
);
