import { useEffect, useState } from "react";
import { Button } from "./ui";

/** Copies a text, then says so for a moment. */
export function CopyButton({ text, label, done, primary }: { text: string; label: string; done: string; primary?: boolean }) {
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return;
    const timer = setTimeout(() => setCopied(false), 2500);
    return () => clearTimeout(timer);
  }, [copied]);
  return (
    <Button
      type="button"
      variant={primary ? "primary" : "secondary"}
      onClick={() => {
        // Refused by some browsers: the text is still in the field, to copy by hand.
        navigator.clipboard?.writeText(text).then(() => setCopied(true), () => undefined);
      }}
    >
      <span aria-live="polite">{copied ? done : label}</span>
    </Button>
  );
}
