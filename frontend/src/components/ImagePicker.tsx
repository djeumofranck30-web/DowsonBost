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
  onPick: (file: File) => Promise<unknown>;
  onRemove: () => Promise<unknown> | void;
}

/** Buttons to choose, change or remove one picture. The preview is up to the page. */
export function ImagePicker({ label, hint, filled, onPick, onRemove }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const [tooLarge, setTooLarge] = useState(false);
  const upload = useMutation({ mutationFn: onPick });
  const remove = useMutation({ mutationFn: async () => onRemove() });

  function pick(file: File | undefined) {
    if (!file) return;
    remove.reset();
    upload.reset();
    setTooLarge(file.size > MAX_BYTES);
    if (file.size <= MAX_BYTES) upload.mutate(file);
  }

  const failure = upload.error ?? remove.error;
  return (
    <div className="stack">
      <p className="muted small">{hint}</p>
      <input
        ref={input}
        type="file"
        accept="image/jpeg,image/png,image/webp"
        hidden
        aria-label={label}
        onChange={(e) => {
          pick(e.target.files?.[0]);
          e.target.value = "";
        }}
      />
      <div className="row">
        <Button type="button" variant="secondary" busy={upload.isPending} onClick={() => input.current?.click()}>
          {filled ? t("Changer l'image") : t("Choisir une image")}
        </Button>
        {filled ? (
          <Button type="button" variant="secondary" busy={remove.isPending} disabled={upload.isPending || remove.isPending} onClick={() => remove.mutate()}>
            {t("Retirer")}
          </Button>
        ) : null}
      </div>
      <Alert>{tooLarge ? t("L'image dépasse 10 Mo.") : failure instanceof Error ? failure.message : ""}</Alert>
    </div>
  );
}
