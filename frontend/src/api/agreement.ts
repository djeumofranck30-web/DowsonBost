import { useQuery, useQueryClient } from "@tanstack/react-query";
import { get } from "./client";

export interface Blank {
  id: number;
  section: string;
  before: string;
  /** Words that hold the place in the document: "[nom du tuteur]". */
  written: string;
  after: string;
  /** Empty: left as it is. "ask": asked under `label`. */
  field: string;
  label: string;
}

/** The internship agreement of the school: its own Word document. */
export interface Agreement {
  filename: string;
  updated_at: string;
  /** The school said what goes in each blank. */
  checked: boolean;
  blanks: Blank[];
  /** Just after it was sent: false when the AI did not answer. */
  by_ai?: boolean;
}

const KEY = ["school", "agreement"];

export const useAgreement = (enabled: boolean) =>
  useQuery({ queryKey: KEY, queryFn: () => get<{ agreement: Agreement | null }>("/school/agreement"), enabled });

export function useStoreAgreement() {
  const queryClient = useQueryClient();
  return (answer: { agreement: Agreement | null }) => queryClient.setQueryData(KEY, answer);
}
