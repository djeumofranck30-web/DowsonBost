import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { del } from "../api/client";
import { APPLICATION_STATUSES, type MyApplication, type OtherReview } from "../api/company";
import { t } from "../i18n";
import { formatDate } from "../lib/format";
import { CandidateInterview } from "./Interview";
import { MyReview } from "./RecruitmentReview";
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
        {application.can_review && application.company_id ? (
          <MyReview company={{ id: application.company_id, name: application.company }} review={application.review ?? null} />
        ) : null}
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
export function CompanyApplications({ applications, otherReviews = [] }: { applications: MyApplication[]; otherReviews?: OtherReview[] }) {
  if (applications.length + otherReviews.length === 0) return null;
  return (
    <Card title={t("Mes candidatures auprès des entreprises")} voice="company-applications">
      <div className="app-list">
        {applications.map((application) => (
          <ApplicationRow key={application.id} application={application} />
        ))}
        {otherReviews.map((review) => (
          <div className="app-row" key={`review-${review.company_id}`}>
            <div className="app-main">
              <h3>{review.company}</h3>
              <MyReview company={{ id: review.company_id, name: review.company }} review={review} />
            </div>
          </div>
        ))}
      </div>
    </Card>
  );
}
