import { useMutation, useQueryClient } from "@tanstack/react-query";
import { patch, post } from "../api/client";
import type { ApplicationEntry } from "../api/types";
import { celebrate } from "../lib/confetti";
import { useFormOptions } from "./SearchFields";
import { Select } from "./ui";
import { t } from "../i18n";

const GOOD_NEWS = new Set(["interview", "offer"]);

interface Change {
  resultId: number;
  status: string;
  notes: string;
  next: string;
}

/** Changes the status of one offer. Marking a new offer as applied records the application. */
export function useStatusChange(invalidate: unknown[][] = []) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ resultId, status, notes, next }: Change) =>
      status === "new" && next === "applied"
        ? post("/applications", { result_id: resultId, channel: "manual", status: next })
        : patch(`/applications/${resultId}`, { status: next, notes }),
    // The list follows at once; the server's answer then confirms it or puts it back.
    onMutate: ({ resultId, next }) => {
      queryClient.setQueryData<ApplicationEntry[]>(["applications"], (list) =>
        list?.map((entry) => (entry.result_id === resultId ? { ...entry, application_status: next } : entry)),
      );
    },
    onSuccess: (_, { next }) => {
      if (GOOD_NEWS.has(next)) celebrate();
    },
    onSettled: () => {
      for (const key of [["workspace"], ["applications"], ["control-center"], ["today"], ...invalidate]) {
        queryClient.invalidateQueries({ queryKey: key });
      }
    },
  });
}

interface Props {
  resultId: number;
  status: string;
  notes: string;
  /** Extra query keys to refresh after a change. */
  invalidate?: unknown[][];
}

/** Application status of one offer. */
export function StatusSelect({ resultId, status, notes, invalidate }: Props) {
  const statuses = useFormOptions().data?.application_statuses ?? [];
  const update = useStatusChange(invalidate);
  return (
    <Select
      aria-label={t("Statut de la candidature")}
      value={status}
      disabled={update.isPending}
      onChange={(e) => update.mutate({ resultId, status, notes, next: e.target.value })}
    >
      {statuses.map((s) => (
        <option key={s.value} value={s.value}>
          {s.label}
        </option>
      ))}
    </Select>
  );
}
