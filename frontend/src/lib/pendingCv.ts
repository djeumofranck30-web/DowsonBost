/** CV that filled in the profile, kept until the first analysis (in memory only). */
let pending: { email: string; file: File } | null = null;

const same = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase();

export function keepPendingCv(email: string, file: File | null): void {
  pending = file ? { email, file } : null;
}

/** Only for the account it was chosen for: the browser may be shared. */
export function pendingCvFor(email: string): File | null {
  return pending && same(pending.email, email) ? pending.file : null;
}
