import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import "./style.css";
// CHP-ASSEMBLY-01: the interface follows the server profile; an unreadable or unknown profile is not guessed.
const root=ReactDOM.createRoot(document.getElementById("root")!);
fetch("/api/profile").then(r=>r.ok?r.json():Promise.reject(new Error(`HTTP ${r.status}`))).then(({profile})=>{
  if(profile!=="full"&&profile!=="alpha")throw new Error("Unknown server profile");
  root.render(<React.StrictMode><App alpha={profile==="alpha"}/></React.StrictMode>);
}).catch(e=>root.render(<p role="alert" className="error">VitriFit could not read the server profile ({String(e?.message??e)}). Restart the local server.</p>));
