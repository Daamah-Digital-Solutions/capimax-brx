import { createRoot } from "react-dom/client";
import App from "./App.tsx";
import { LanguageProvider } from "@/contexts/LanguageContext";
import { AuthProvider } from "@/contexts/AuthContext";
import ErrorBoundary from "@/components/ErrorBoundary";
import { installThirdPartyErrorGuards } from "@/lib/thirdPartyErrors";
import { installErrorReporter } from "@/lib/errorReporter";
import { initTheme } from "@/lib/theme";
import { registerSW } from "virtual:pwa-register";
import "./index.css";

installThirdPartyErrorGuards();
installErrorReporter();
initTheme();

// The service worker updates itself (registerType "autoUpdate"); once a new version takes over an open
// page, the page reloads so nobody keeps running the previous release (e.g. a new route showing 404).
// An open tab also checks for a new version every hour.
registerSW({
  immediate: true,
  onRegisteredSW(_url, registration) {
    if (registration) setInterval(() => registration.update().catch(() => undefined), 60 * 60 * 1000);
  },
});

createRoot(document.getElementById("root")!).render(
  <ErrorBoundary>
    <LanguageProvider>
      <AuthProvider>
        <App />
      </AuthProvider>
    </LanguageProvider>
  </ErrorBoundary>
);

