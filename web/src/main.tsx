import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { DiscoveryOneApp } from "./components/DiscoveryOneApp";
import { DiscoveryOneSidebar } from "./components/DiscoveryOneSidebar";
import "./styles/tokens.css";
import "./styles/global.css";
import "./lib/theme";

// Discard credentials saved by older clients before any lazy panel opens.
if (import.meta.env.MODE !== 'pages') try {
  localStorage.removeItem("discovery-one.adminToken");
  localStorage.removeItem("discovery-one-model-settings");
} catch { /* storage disabled */ }

if (import.meta.env.MODE === "pages" && location.hash) history.replaceState(null, "", location.pathname);
const params = new URLSearchParams(location.search);
/** ?demo (or ?rec) plays the scripted 10-s stage; by default the app opens (sidebar + reader) */
const DEMO = import.meta.env.MODE !== "pages" && (params.has("demo") || params.has("rec") || location.hash === "#rec");

createRoot(document.getElementById("root")!).render(
  <StrictMode>{DEMO ? <DiscoveryOneSidebar /> : <DiscoveryOneApp />}</StrictMode>,
);
