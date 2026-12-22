import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { AppProvider } from "./context";
import "./styles.css";
import { installCompat } from "./compat";

// Anciens moteurs (app Mac sur un vieux macOS) : émule ce qui manque avant le premier affichage
installCompat();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <AppProvider>
      <App />
    </AppProvider>
  </StrictMode>,
);
