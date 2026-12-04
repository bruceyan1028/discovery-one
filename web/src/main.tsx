import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { SafelightApp } from "./components/SafelightApp";
import { SafelightSidebar } from "./components/SafelightSidebar";
import "./styles/tokens.css";
import "./styles/global.css";
import "./lib/theme";

const params = new URLSearchParams(location.search);
/** ?demo (or ?rec) plays the scripted 10-s stage; by default the app opens (sidebar + reader) */
const DEMO = params.has("demo") || params.has("rec") || location.hash === "#rec";

createRoot(document.getElementById("root")!).render(
  <StrictMode>{DEMO ? <SafelightSidebar /> : <SafelightApp />}</StrictMode>,
);
