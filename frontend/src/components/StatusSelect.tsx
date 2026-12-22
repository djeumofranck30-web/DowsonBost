import { useMutation, useQueryClient } from "@tanstack/react-query";
import { patch, post } from "../api/client";
import { useFormOptions } from "./SearchFields";
import { Select } from "./ui";
import { t } from "../i18n";

interface Props {
  resultId: number;
  status: string;
  notes: string;
  /** Extra query keys to refresh after a change. */
  invalidate?: unknown[][];
}

/** Application status of one offer. Marking a new offer as applied records the application. */
export function StatusSelect({ resultId, status, notes, invalidate = [] }: Props) {
  const queryClient = useQueryClient();
  const statuses = useFormOptions().data?.application_statuses ?? [];
  const update = useMutation({
    mutationFn: (next: string) =>
      status === "new" && next === "applied"
        ? post("/applications", { result_id: resultId, channel: "manual", status: next })
        : patch(`/applications/${resultId}`, { status: next, notes }),
    onSuccess: () => {
      for (const key of [["workspace"], ["applications"], ["control-center"], ["today"], ...invalidate]) {
        queryClient.invalidateQueries({ queryKey: key });
      }
    },
  });
  return (
    <Select
      aria-label={t("Statut de la candidature")}
      value={status}
      disabled={update.isPending}
      onChange={(e) => update.mutate(e.target.value)}
    >
      {statuses.map((s) => (
        <option key={s.value} value={s.value}>
          {s.label}
        </option>
      ))}
    </Select>
  );
}
