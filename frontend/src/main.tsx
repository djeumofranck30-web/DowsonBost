import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import "./lib/install";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { ApiError } from "./api/client";
import { App } from "./App";
import { AuthProvider } from "./auth/AuthContext";
import { ErrorBoundary } from "./components/Problem";
import { loadLanguage } from "./i18n";
import { watchFailures } from "./lib/failures";
import { reloadWhenOutdated } from "./lib/pages";
import "@fontsource-variable/figtree";
import "@fontsource-variable/schibsted-grotesk";
import "./styles.css";

/** Asking again changes nothing: the page does not exist, or is not for this person. */
const refused = (error: Error) => error instanceof ApiError && error.status >= 400 && error.status < 500;

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: (count, error) => count < 1 && !refused(error), refetchOnWindowFocus: false } },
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
watchFailures();
// Without its texts, the interface is shown in French.
void loadLanguage().catch(() => undefined).then(start);
