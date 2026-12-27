import { useQuery } from "@tanstack/react-query";
import { get } from "../api/client";
import type { FullResult } from "../api/types";
import { t } from "../i18n";
import { ApplyPanel } from "./ApplyPanel";
import { Alert, Loading } from "./ui";

/**
 * « Postuler automatiquement » outside an analysis: the same panel, which starts on its own.
 * The candidate only answers about the skills, rereads, and confirms the e-mail.
 */
export function AutoApply({ resultId }: { resultId: number }) {
  const { data, error } = useQuery({ queryKey: ["result", resultId], queryFn: () => get<FullResult>(`/results/${resultId}`) });
  if (error) return <Alert>{t("Impossible de charger le détail.")}</Alert>;
  return data ? <ApplyPanel result={data} auto /> : <Loading rows={1} />;
}
