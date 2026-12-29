import { Component, type ReactNode } from "react";
import { t } from "../i18n";
import { tellFailure } from "../lib/failures";
import { Alert, Button } from "./ui";

/** Shown instead of the whole page, with the only thing to do. */
export function Problem({ message }: { message: string }) {
  return (
    <div className="problem stack">
      <strong>DowsonBost</strong>
      <Alert>{message}</Alert>
      <Button onClick={() => window.location.reload()}>{t("Recharger la page")}</Button>
    </div>
  );
}

/** Without it, an error while drawing a page leaves the screen blank. */
export class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error: unknown) {
    tellFailure(error);
  }

  render() {
    if (this.state.failed) return <Problem message={t("Cette page a rencontré un problème.")} />;
    return this.props.children;
  }
}
