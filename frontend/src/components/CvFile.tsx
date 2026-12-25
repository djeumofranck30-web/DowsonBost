import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef } from "react";
import type { CvFileInfo } from "../api/company";
import { del, get, getBlob, put } from "../api/client";
import { t } from "../i18n";
import { downloadBlob } from "../lib/download";
import { formatDate } from "../lib/format";
import { Alert, Button } from "./ui";

/** Button that downloads a CV kept by the server. */
export function DownloadCv({ path, filename, label }: { path: string; filename: string; label: string }) {
  const download = useMutation({
    mutationFn: async () => {
      const blob = await getBlob(path);
      if (!blob) throw new Error(t("Ce fichier n'est plus disponible."));
      downloadBlob(filename, blob);
    },
  });
  return (
    <>
      <Button type="button" variant="secondary" busy={download.isPending} onClick={() => download.mutate()}>
        {label}
      </Button>
      <Alert>{download.error instanceof Error ? download.error.message : ""}</Alert>
    </>
  );
}

/** The CV file companies receive with an application: see it, change it, remove it. */
export function MyCvFile({ removable = false }: { removable?: boolean }) {
  const queryClient = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const { data, error } = useQuery({
    queryKey: ["cv-file"],
    queryFn: () => get<{ file: CvFileInfo | null }>("/me/cv-file").then((r) => r.file),
  });
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["cv-file"] });
  const upload = useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return put("/me/cv-file", form);
    },
    onSuccess: refresh,
  });
  const remove = useMutation({ mutationFn: () => del("/me/cv-file"), onSuccess: refresh });
  if (data === undefined) return <Alert>{error instanceof Error ? error.message : ""}</Alert>;
  const problem = upload.error ?? remove.error;
  return (
    <div className="stack">
      <p>
        {data
          ? t("Votre CV ({kind}) ajouté le {date} est prêt à être joint.", {
              kind: data.kind === "pdf" ? "PDF" : "Word",
              date: formatDate(data.uploaded_at, false),
            })
          : t("Votre fichier CV n'est pas encore enregistré : sans lui, l'entreprise reçoit seulement le texte.")}
      </p>
      <div className="row">
        {data ? <DownloadCv path="/me/cv-file/content" filename={`CV.${data.kind}`} label={t("Voir mon CV")} /> : null}
        <Button type="button" variant="secondary" busy={upload.isPending} onClick={() => input.current?.click()}>
          {data ? t("Changer de fichier") : t("Joindre mon CV")}
        </Button>
        {data && removable ? (
          <Button type="button" variant="secondary" busy={remove.isPending} onClick={() => remove.mutate()}>
            {t("Retirer le fichier")}
          </Button>
        ) : null}
      </div>
      <input
        ref={input}
        type="file"
        hidden
        aria-label={t("Fichier CV")}
        accept=".pdf,.docx"
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = "";
          if (file) upload.mutate(file);
        }}
      />
      <Alert>{problem instanceof Error ? problem.message : ""}</Alert>
    </div>
  );
}
