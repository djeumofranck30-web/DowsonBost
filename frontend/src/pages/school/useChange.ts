import { useMutation, useQueryClient } from "@tanstack/react-query";

/** A change to the students of the school: every page that shows them is read again. */
export function useChange<T = void>(change: (value: T) => Promise<unknown>, after?: () => void) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: change,
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["school"] });
      after?.();
    },
  });
}

export const problemOf = ({ error }: { error: unknown }) => (error instanceof Error ? error.message : "");
