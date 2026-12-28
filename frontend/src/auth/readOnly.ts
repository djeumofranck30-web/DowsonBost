import { useAuth } from "./AuthContext";

/** A recruiter who reads everything and changes nothing: the server refuses the rest. */
export function useReadOnly(): boolean {
  return useAuth().user?.company_role === "read";
}
