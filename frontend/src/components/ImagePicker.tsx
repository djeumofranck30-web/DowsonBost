import { useMutation } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { t } from "../i18n";
import { Alert, Button } from "./ui";

const MAX_BYTES = 10 * 1024 * 1024;

interface Props {
  /** Name of the file field, for screen readers. */
  label: string;
  hint: string;
  filled: boolean;
  /** Called once per file, one after the other. */
  onPick: (file: File) => Promise<unknown>;
  /** Several files at once. */
  multiple?: boolean;
  /** Text of the button. */
  action?: string;
  onRemove?: () => Promise<unknown> | void;
}

/** Buttons to choose, change or remove a picture. The preview is up to the page. */
export function ImagePicker({ label, hint, filled, onPick, multiple = false, action, onRemove }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const [tooLarge, setTooLarge] = useState(false);
  const upload = useMutation({
    mutationFn: async (files: File[]) => {
      for (const file of files) await onPick(file);
    },
  });
  const remove = useMutation({ mutationFn: async () => onRemove?.() });

  function pick(files: File[]) {
    if (!files.length) return;
    remove.reset();
    upload.reset();
    const suitable = files.filter((file) => file.size <= MAX_BYTES);
    setTooLarge(suitable.length < files.length);
    if (suitable.length) upload.mutate(suitable);
  }

  const failure = upload.error ?? remove.error;
  return (
    <div className="stack">
      <p className="muted small">{hint}</p>
      <input
        ref={input}
        type="file"
        accept="image/jpeg,image/png,image/webp"
        multiple={multiple}
        hidden
        aria-label={label}
        onChange={(e) => {
          pick([...(e.target.files ?? [])]);
          e.target.value = "";
        }}
      />
      <div className="row">
        <Button type="button" variant="secondary" busy={upload.isPending} onClick={() => input.current?.click()}>
          {action ?? (filled ? t("Changer l'image") : t("Choisir une image"))}
        </Button>
        {filled && onRemove ? (
          <Button type="button" variant="secondary" busy={remove.isPending} disabled={upload.isPending || remove.isPending} onClick={() => remove.mutate()}>
            {t("Retirer")}
          </Button>
        ) : null}
      </div>
      <Alert>{tooLarge ? t("L'image dépasse 10 Mo.") : failure instanceof Error ? failure.message : ""}</Alert>
    </div>
  );
}
