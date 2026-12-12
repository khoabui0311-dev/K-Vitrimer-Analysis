import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import AlphaApp from "./AlphaApp";
import "./style.css";
// The Structural Alpha server (vitrifit2/alpha.py) identifies itself; the full CL68 app renders otherwise.
const root = ReactDOM.createRoot(document.getElementById("root")!);
fetch("/api/health").then(r => r.json()).catch(() => ({})).then((health: { profile?: string }) =>
  root.render(<React.StrictMode>{health.profile === "structural-alpha-m1" ? <AlphaApp /> : <App />}</React.StrictMode>));
