import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import "./lib/install";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { App } from "./App";
import { AuthProvider } from "./auth/AuthContext";
import { ErrorBoundary } from "./components/Problem";
import { loadLanguage } from "./i18n";
import { reloadWhenOutdated } from "./lib/pages";
import "@fontsource-variable/figtree";
import "@fontsource-variable/schibsted-grotesk";
import "./styles.css";

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } },
});

function start() {
  createRoot(document.getElementById("root")!).render(
    <StrictMode>
      <ErrorBoundary>
        <QueryClientProvider client={queryClient}>
          <BrowserRouter basename={import.meta.env.BASE_URL}>
            <AuthProvider>
              <App />
            </AuthProvider>
          </BrowserRouter>
        </QueryClientProvider>
      </ErrorBoundary>
    </StrictMode>,
  );
}

reloadWhenOutdated();
// Without its texts, the interface is shown in French.
void loadLanguage().catch(() => undefined).then(start);
