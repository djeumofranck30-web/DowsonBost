import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { put } from "../api/client";
import { usePool, type PoolPerson } from "../api/company";
import { useAuth } from "../auth/AuthContext";
import { t } from "../i18n";
import { Alert, Button, Field, TextArea, TextInput } from "./ui";

/** Why this person, in which list, and when to write to them again. */
export function PoolForm({ candidateId, person, onDone }: { candidateId: number; person?: PoolPerson; onDone: () => void }) {
  const queryClient = useQueryClient();
  const [note, setNote] = useState(person?.note ?? "");
  const [tags, setTags] = useState(person?.tags.join(", ") ?? "");
  const [remind, setRemind] = useState(person?.remind_on ?? "");
  const save = useMutation({
    mutationFn: () =>
      put(`/company/pool/${candidateId}`, { note, tags: tags.split(",").map((tag) => tag.trim()).filter(Boolean), remind_on: remind }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["company", "pool"] });
      onDone();
    },
  });
  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate();
  }
  return (
    <form className="confirm stack" onSubmit={submit}>
      <Field label={t("Pourquoi garder ce profil ? (facultatif)")} hint={t("Restez professionnel : la personne peut lire cette note.")}>
        <TextArea rows={2} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />
      </Field>
      <div className="grid-2">
        <Field label={t("Étiquettes (facultatif)")} hint={t("Séparées par des virgules : cuisine, été 2027")}>
          <TextInput maxLength={200} value={tags} onChange={(e) => setTags(e.target.value)} />
        </Field>
        <Field label={t("Me le rappeler le (facultatif)")}>
          <TextInput type="date" value={remind} onChange={(e) => setRemind(e.target.value)} />
        </Field>
      </div>
      <Alert>{save.error instanceof Error ? save.error.message : ""}</Alert>
      <div className="row">
        <Button type="submit" busy={save.isPending}>
          {person ? t("Enregistrer") : t("Garder dans le vivier")}
        </Button>
        <Button type="button" variant="secondary" onClick={onDone}>
          {t("Annuler")}
        </Button>
      </div>
    </form>
  );
}

/** « offers » and « read » do not open the pool. */
export function usePoolAccess(): { read: boolean; write: boolean } {
  const role = useAuth().user?.company_role;
  return { read: role !== "offers", write: role !== "offers" && role !== "read" };
}

export function KeepInPool({ candidateId, name }: { candidateId: number; name: string }) {
  const { write } = usePoolAccess();
  const kept = usePool(write).data?.some((person) => person.id === candidateId);
  const [open, setOpen] = useState(false);
  if (!write) return null;
  if (open) return <PoolForm candidateId={candidateId} onDone={() => setOpen(false)} />;
  return kept ? (
    <span className="tag tag-flat">{t("Dans votre vivier")}</span>
  ) : (
    <button type="button" className="link-button" aria-label={t("Garder {name} dans le vivier", { name })} onClick={() => setOpen(true)}>
      {t("Garder pour plus tard")}
    </button>
  );
}
