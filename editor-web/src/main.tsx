import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { App } from "./App";
import "./index.css";
import "./i18n";
import { installBackendWatch } from "./lib/backend-link";
import { installScrollRows } from "./lib/scroll-row";

installScrollRows();
installBackendWatch();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
