import { useState, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type SyntheticEvent, type TextareaHTMLAttributes } from "react";
import { t } from "../i18n";
import { Icon } from "./Icon";
import { openPanelOf } from "./Panels";

interface FieldProps {
  label: string;
  hint?: string;
  children: ReactNode;
  /** Several controls (chips, a list…): a <fieldset> instead of a <label>. */
  group?: boolean;
}

export function Field({ label, hint, children, group = false }: FieldProps) {
  if (group) {
    return (
      <fieldset className="field">
        <legend className="field-label">{label}</legend>
        {children}
        {hint ? <span className="field-hint">{hint}</span> : null}
      </fieldset>
    );
  }
  return (
    <label className="field">
      <span className="field-label">{label}</span>
      {children}
      {hint ? <span className="field-hint">{hint}</span> : null}
    </label>
  );
}

export function TextInput(props: InputHTMLAttributes<HTMLInputElement>) {
  return <input className="input" {...props} />;
}

export function TextArea(props: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea className="input" rows={4} {...props} />;
}

export function Select(props: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select className="input" {...props} />;
}

export function Alert({ kind = "error", children }: { kind?: "error" | "success" | "info"; children: ReactNode }) {
  if (!children) return null;
  return (
    <div className={`alert alert-${kind}`} role={kind === "error" ? "alert" : "status"}>
      {children}
    </div>
  );
}

/** Instead of a page that could not be read: its title stays, for those who move by headings. */
export function PageProblem({ title, error }: { title: string; error: unknown }) {
  return (
    <div className="page">
      <h1>{title}</h1>
      <Alert>{error instanceof Error ? error.message : t("Chargement impossible.")}</Alert>
    </div>
  );
}

export function Button({
  variant = "primary",
  busy = false,
  children,
  onClick,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "danger"; busy?: boolean }) {
  return (
    // Busy, it answers no more but keeps the keyboard, which a disabled button would lose.
    <button
      className={`btn btn-${variant}`}
      aria-disabled={busy || undefined}
      onClick={busy ? (event) => event.preventDefault() : onClick}
      {...props}
    >
      {busy ? (
        <>
          <span className="sr-only">{children}</span>
          <span className="dots" aria-hidden="true">
            <i />
            <i />
            <i />
          </span>
        </>
      ) : (
        children
      )}
    </button>
  );
}

/** `voice`: name of the card for the voice assistant, see voice/guides.ts. */
export function Card({ id, title, children, actions, voice }: { id?: string; title?: string; children: ReactNode; actions?: ReactNode; voice?: string }) {
  return (
    <section className="card" id={id} data-voice={voice}>
      {title || actions ? (
        <header className="card-head">
          {title ? <h2>{title}</h2> : <span />}
          {actions}
        </header>
      ) : null}
      {children}
    </section>
  );
}

/** Card folded behind its title, with a one-line summary of what it holds. */
export function FoldCard({
  id,
  title,
  summary,
  open = false,
  voice,
  children,
}: {
  /** To open it from elsewhere, see `openCard`. */
  id?: string;
  title: string;
  summary?: string;
  open?: boolean;
  voice?: string;
  children: ReactNode;
}) {
  return (
    <details className="card fold" id={id} open={open} data-voice={voice}>
      <summary>
        <h2>{title}</h2>
        {summary ? <span className="muted small fold-summary">{summary}</span> : null}
      </summary>
      <div className="fold-body">{children}</div>
    </details>
  );
}

export function openCard(id: string) {
  const card = document.getElementById(id);
  if (!(card instanceof HTMLDetailsElement)) return;
  openPanelOf(card);
  card.open = true;
  card.scrollIntoView?.({ behavior: "smooth", block: "start" });
  card.querySelector("summary")?.focus({ preventScroll: true });
}

/** For `onInvalidCapture` on a form: the browser cannot point at a wrong field that is folded or in another part of the page. */
export function showInvalid(event: SyntheticEvent) {
  const field = event.target as HTMLElement;
  if (field.closest("form")?.querySelector(":invalid:not(form, fieldset)") !== field) return; // only the first one is shown
  openPanelOf(field);
  for (let fold = field.closest("details"); fold; fold = fold.parentElement?.closest("details") ?? null) fold.open = true;
}

/** `busy`: the last choice is being saved. The box waits, without losing the keyboard. */
export function Checkbox({ label, busy = false, onChange, ...props }: InputHTMLAttributes<HTMLInputElement> & { label: string; busy?: boolean }) {
  return (
    <label className="checkbox">
      <input type="checkbox" aria-disabled={busy || undefined} onChange={busy ? () => undefined : onChange} {...props} />
      <span>{label}</span>
    </label>
  );
}

/** Shown while a whole page arrives: the steps of the logo rise in turn. */
export function PageWaiting() {
  return (
    <p className="muted center waiting">
      <span className="waiting-steps" aria-hidden="true">
        <i />
        <i />
        <i />
      </span>
      {t("Chargement…")}
    </p>
  );
}

/** Grey shapes shown while a page loads. */
export function Loading({ rows = 3 }: { rows?: number }) {
  return (
    <div className="loading" role="status">
      <span className="sr-only">{t("Chargement…")}</span>
      {Array.from({ length: rows }, (_, index) => (
        <span className="skeleton" key={index} />
      ))}
    </div>
  );
}

/** File field on which a file can also be dropped. */
export function FileDrop({ text, ...props }: InputHTMLAttributes<HTMLInputElement> & { text: string }) {
  const [over, setOver] = useState(false);
  return (
    <span className={`drop ${over ? "drop-over" : ""}`}>
      <Icon name="upload" size={28} />
      <span>{text}</span>
      <input
        type="file"
        {...props}
        onDragEnter={() => setOver(true)}
        onDragLeave={() => setOver(false)}
        onDrop={() => setOver(false)}
      />
    </span>
  );
}
