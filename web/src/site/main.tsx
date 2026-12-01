import "@fontsource/courier-prime/400.css";
import "@fontsource/courier-prime/700.css";
import "../styles.css";
import "./site.css";

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { Site } from "./Site";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Site />
  </StrictMode>,
);
