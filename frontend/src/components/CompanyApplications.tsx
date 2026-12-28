import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { del } from "../api/client";
import { APPLICATION_STATUSES, type MyApplication } from "../api/company";
import { t } from "../i18n";
import { formatDate } from "../lib/format";
import { CandidateInterview } from "./Interview";
import { SkillsTest } from "./SkillsTest";
import { Alert, Button, Card } from "./ui";

function ApplicationRow({ application }: { application: MyApplication }) {
  const queryClient = useQueryClient();
  const [asking, setAsking] = useState(false);
  const withdraw = useMutation({
    mutationFn: () => del(`/company-applications/${application.id}`),
    onSuccess: () => {
      for (const key of [["company-applications"], ["company-offers"], ["control-center"], ["workspace"]]) {
        queryClient.invalidateQueries({ queryKey: key });
      }
    },
  });
  return (
    <div className="app-row">
      <div className="app-main">
        <h3>
          {application.title}
          <span className="tag">{t(APPLICATION_STATUSES[application.status] ?? application.status)}</span>
        </h3>
        <p className="muted small">
          {application.company} · {formatDate(application.created_at, false)}
        </p>
        <CandidateInterview application={application} />
        <SkillsTest offerId={application.offer_id} test={application.test} company={application.company} />
        <Alert>{withdraw.error instanceof Error ? withdraw.error.message : ""}</Alert>
      </div>
      <Button
        type="button"
        variant={asking ? "danger" : "secondary"}
        busy={withdraw.isPending}
        onClick={() => (asking ? withdraw.mutate() : setAsking(true))}
      >
        {asking ? t("Confirmer le retrait") : t("Retirer")}
      </Button>
    </div>
  );
}

/** Applications to the offers companies posted on DowsonBost. The company sets their status. */
export function CompanyApplications({ applications }: { applications: MyApplication[] }) {
  if (applications.length === 0) return null;
  return (
    <Card title={t("Mes candidatures auprès des entreprises")} voice="company-applications">
      <div className="app-list">
        {applications.map((application) => (
          <ApplicationRow key={application.id} application={application} />
        ))}
      </div>
    </Card>
  );
}
