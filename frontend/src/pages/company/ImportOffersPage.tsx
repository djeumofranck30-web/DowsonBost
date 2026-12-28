import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { getBlob, post } from "../../api/client";
import { OFFER_STATUSES } from "../../api/company";
import { Alert, Button, Card, Checkbox, FileDrop } from "../../components/ui";
import { t } from "../../i18n";
import { downloadBlob } from "../../lib/download";

interface Line {
  line: number;
  ready: boolean;
  savable: boolean;
  /** Number of the offer once saved. */
  saved: number;
  problem: string;
  status: string;
  title: string;
  city: string;
  contract_type: string;
}

/** Many offers from a spreadsheet: first a look at each line, then the import. */
export function ImportOffersPage() {
  const queryClient = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [publish, setPublish] = useState(true);
  const template = useMutation({
    mutationFn: async () => {
      const blob = await getBlob("/company/import-offers/template");
      if (blob) downloadBlob("offres-dowsonbost.csv", blob);
    },
  });
  const send = useMutation({
    mutationFn: ({ chosen, save }: { chosen: File; save: boolean }) => {
      const form = new FormData();
      form.append("file", chosen);
      form.append("save", String(save));
      form.append("publish", String(publish));
      return post<{ lines: Line[] }>("/company/import-offers", form).then((r) => r.lines);
    },
    onSuccess: (_, { save }) => (save ? queryClient.invalidateQueries({ queryKey: ["company"] }) : undefined),
  });
  const lines = send.data ?? [];
  const done = Boolean(send.variables?.save) && send.isSuccess;
  const savable = lines.filter((line) => line.savable).length;
  const state = (line: Line) => {
    if (done) return line.saved ? t(OFFER_STATUSES[line.status] ?? line.status) : t("Non importée");
    return !line.savable ? t("À corriger") : line.ready ? t("Prête") : t("En brouillon");
  };
  return (
    <div className="page">
      <Link to="/">{t("Mes offres")}</Link>
      <h1>{t("Importer plusieurs offres")}</h1>
      <Card title={t("1. Préparer le fichier")}>
        <div className="stack">
          <p>{t("Partez de notre modèle, ou d'un export de votre logiciel : une ligne par offre, avec le nom des colonnes en haut. Depuis Excel ou Google Sheets, enregistrez en CSV.")}</p>
          <div>
            <Button type="button" variant="secondary" busy={template.isPending} onClick={() => template.mutate()}>
              {t("Télécharger le modèle")}
            </Button>
          </div>
        </div>
      </Card>
      <Card title={t("2. Vérifier avant d'importer")}>
        <div className="stack">
          <FileDrop
            text={file ? file.name : t("Choisissez ou déposez votre fichier CSV")}
            accept=".csv,text/csv,.txt"
            aria-label={t("Fichier des offres")}
            onChange={(event) => {
              const chosen = event.target.files?.[0];
              event.target.value = "";
              if (!chosen) return;
              setFile(chosen);
              send.mutate({ chosen, save: false });
            }}
          />
          <Alert>{[send.error, template.error].map((error) => (error instanceof Error ? error.message : "")).join("")}</Alert>
          {lines.length ? (
            <div className="table-scroll">
              <table className="lines">
                <thead>
                  <tr>
                    <th scope="col">{t("Ligne")}</th>
                    <th scope="col">{t("Offre")}</th>
                    <th scope="col">{t("État")}</th>
                  </tr>
                </thead>
                <tbody>
                  {lines.map((line) => (
                    <tr key={line.line}>
                      <td>{line.line}</td>
                      <td>
                        {line.saved ? <Link to={`/offres/${line.saved}`}>{line.title}</Link> : <strong>{line.title || t("Sans titre")}</strong>}
                        <span className="muted small"> {[line.contract_type ? t(line.contract_type) : "", line.city].filter(Boolean).join(" · ")}</span>
                        {line.problem ? <p className="small">{line.problem}</p> : null}
                      </td>
                      <td>
                        <span className={`tag tag-flat ${line.ready && !line.problem ? "" : "tag-warn"}`}>{state(line)}</span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
          {done ? (
            <Alert kind="success">
              {t("Offres importées : {count}.", { count: lines.filter((line) => line.saved).length })} <Link to="/">{t("Voir mes offres")}</Link>
            </Alert>
          ) : savable ? (
            <>
              <Checkbox label={t("Publier tout de suite les offres prêtes")} checked={publish} onChange={(e) => setPublish(e.target.checked)} />
              <p className="muted small">{t("Une ligne incomplète est gardée en brouillon. Une ligne à corriger n'est pas importée.")}</p>
              <div>
                <Button type="button" busy={send.isPending} onClick={() => file && send.mutate({ chosen: file, save: true })}>
                  {t("Importer {count} offres", { count: savable })}
                </Button>
              </div>
            </>
          ) : null}
        </div>
      </Card>
    </div>
  );
}
