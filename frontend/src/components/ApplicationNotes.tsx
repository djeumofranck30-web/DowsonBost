import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { del, post, put } from "../api/client";
import type { Application, ApplicationNote } from "../api/company";
import { useReadOnly } from "../auth/readOnly";
import { t } from "../i18n";
import { formatDate } from "../lib/format";
import { Collapse } from "./Collapse";
import { Alert, Button, Field, TextArea } from "./ui";

const MAX_NOTE = 2000;

/** Writes a new note, or changes `note`. */
function NoteForm({ application, note, onDone }: { application: Application; note?: ApplicationNote; onDone?: () => void }) {
  const queryClient = useQueryClient();
  const [body, setBody] = useState(note?.body ?? "");
  const save = useMutation({
    mutationFn: () => (note ? put(`/company/notes/${note.id}`, { body }) : post(`/company/applications/${application.id}/notes`, { body })),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["company", "applications"] });
      if (!note) setBody("");
      onDone?.();
    },
  });

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    save.mutate();
  }

  return (
    <form className="stack" onSubmit={onSubmit}>
      <Field
        label={note ? t("Modifier la note") : t("Nouvelle note")}
        hint={t("Restez professionnel : le candidat ne voit pas ces notes sur le site, mais il les reçoit s'il demande une copie de ses données.")}
      >
        <TextArea rows={3} maxLength={MAX_NOTE} value={body} onChange={(e) => setBody(e.target.value)} />
      </Field>
      <Alert>{save.error instanceof Error ? save.error.message : ""}</Alert>
      <div className="row">
        <Button type="submit" className="btn btn-primary btn-small" busy={save.isPending} disabled={!body.trim()}>
          {t("Enregistrer")}
        </Button>
        {onDone ? (
          <Button type="button" className="btn btn-secondary btn-small" onClick={onDone}>
            {t("Annuler")}
          </Button>
        ) : null}
      </div>
    </form>
  );
}

function NoteRow({ application, note }: { application: Application; note: ApplicationNote }) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [asking, setAsking] = useState(false);
  const remove = useMutation({
    mutationFn: () => del(`/company/notes/${note.id}`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["company", "applications"] }),
  });
  if (editing) {
    return (
      <li>
        <NoteForm application={application} note={note} onDone={() => setEditing(false)} />
      </li>
    );
  }
  return (
    <li>
      <p className="muted small">
        {[
          note.author,
          formatDate(note.created_at),
          note.updated_at !== note.created_at ? t("modifiée le {date}", { date: formatDate(note.updated_at) }) : "",
        ]
          .filter(Boolean)
          .join(" · ")}
      </p>
      <p className="pre">{note.body}</p>
      {note.mine ? (
        <div className="row links">
          <button type="button" className="link-button" onClick={() => setEditing(true)}>
            {t("Modifier")}
          </button>
          <button type="button" className="link-button" disabled={remove.isPending} onClick={() => (asking ? remove.mutate() : setAsking(true))}>
            {asking ? t("Confirmer la suppression") : t("Supprimer")}
          </button>
        </div>
      ) : null}
      <Alert>{remove.error instanceof Error ? remove.error.message : ""}</Alert>
    </li>
  );
}

/** Private notes of the company on one application. */
export function ApplicationNotes({ application }: { application: Application }) {
  const readOnly = useReadOnly();
  const [open, setOpen] = useState(false);
  const notes = application.notes ?? [];
  if (readOnly && !notes.length) return null;
  return (
    <div className="stack">
      <div className="row links">
        <button type="button" className="link-button" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
          {open ? t("Masquer les notes") : notes.length ? t("Notes privées ({count})", { count: notes.length }) : t("Ajouter une note")}
        </button>
      </div>
      <Collapse open={open}>
        <div className="detail stack">
          {notes.length > 0 ? (
            <ul className="private-notes">
              {notes.map((note) => (
                <NoteRow key={note.id} application={application} note={note} />
              ))}
            </ul>
          ) : null}
          {readOnly ? null : <NoteForm application={application} />}
        </div>
      </Collapse>
    </div>
  );
}
