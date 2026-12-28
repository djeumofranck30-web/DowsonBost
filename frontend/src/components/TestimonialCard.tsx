import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { del, get, put } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { msg, t } from "../i18n";
import { Alert, Button, Checkbox, Field, FoldCard, TextArea, TextInput } from "./ui";

interface Testimonial {
  body: string;
  job: string;
  status: "waiting" | "online" | "refused";
}

const STATES: Record<Testimonial["status"], string> = {
  waiting: msg("Merci ! Votre témoignage sera relu avant de paraître sur la page d'accueil."),
  online: msg("Votre témoignage est en ligne sur la page d'accueil."),
  refused: msg("Votre témoignage n'a pas été retenu. Vous pouvez le modifier."),
};

function TestimonialForm({ saved }: { saved: Testimonial | null }) {
  const queryClient = useQueryClient();
  const company = useAuth().user?.account_type !== "candidate";
  const [body, setBody] = useState(saved?.body ?? "");
  const [job, setJob] = useState(saved?.job ?? "");
  const [agreed, setAgreed] = useState(false);
  const store = (answer: { testimonial: Testimonial | null }) => queryClient.setQueryData(["testimonial"], answer);
  const save = useMutation({ mutationFn: () => put<{ testimonial: Testimonial }>("/me/testimonial", { body, job, agreed }), onSuccess: store });
  const remove = useMutation({
    mutationFn: () => del<{ testimonial: null }>("/me/testimonial"),
    onSuccess: (answer) => {
      setBody("");
      setJob("");
      store(answer);
    },
  });
  return (
    <form
      className="stack"
      onSubmit={(event: FormEvent) => {
        event.preventDefault();
        save.mutate();
      }}
    >
      {saved ? <Alert kind={saved.status === "refused" ? "error" : "success"}>{t(STATES[saved.status])}</Alert> : null}
      <Field label={t("Ce que DowsonBost a changé pour vous")} hint={t("Entre 40 et 600 caractères. Racontez un fait précis : un délai, une rencontre, un contrat.")}>
        <TextArea rows={4} required minLength={40} maxLength={600} value={body} onChange={(e) => setBody(e.target.value)} />
      </Field>
      <Field label={t("Votre fonction ou votre métier (facultatif)")}>
        <TextInput maxLength={100} value={job} onChange={(e) => setJob(e.target.value)} />
      </Field>
      <Checkbox
        required
        label={company ? t("J'accepte que ce texte paraisse avec mon nom et celui de mon organisation") : t("J'accepte que ce texte paraisse avec mon nom")}
        checked={agreed}
        onChange={(e) => setAgreed(e.target.checked)}
      />
      <Alert>{[save.error, remove.error].map((error) => (error instanceof Error ? error.message : "")).join("")}</Alert>
      <div className="row">
        <Button type="submit" busy={save.isPending}>
          {saved ? t("Enregistrer") : t("Envoyer mon témoignage")}
        </Button>
        {saved ? (
          <Button type="button" variant="secondary" busy={remove.isPending} onClick={() => remove.mutate()}>
            {t("Retirer mon témoignage")}
          </Button>
        ) : null}
      </div>
    </form>
  );
}

export function TestimonialCard() {
  const { data } = useQuery({ queryKey: ["testimonial"], queryFn: () => get<{ testimonial: Testimonial | null }>("/me/testimonial") });
  return (
    <FoldCard title={t("Témoigner")} summary={t("Aidez d'autres personnes à se lancer")}>
      {data ? <TestimonialForm key={data.testimonial ? "saved" : "new"} saved={data.testimonial} /> : null}
    </FoldCard>
  );
}
