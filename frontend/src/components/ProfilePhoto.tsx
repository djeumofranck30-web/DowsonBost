import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { del, getBlob, put } from "../api/client";
import { Alert, Button } from "./ui";
import { t } from "../i18n";

/** Object URL of the candidate's photo, or null. Shared by the sidebar and the profile. */
export function useProfilePhoto(userId: number | undefined): string | null {
  const { data } = useQuery({
    queryKey: ["photo", userId],
    queryFn: () => getBlob("/users/me/photo"),
    enabled: userId !== undefined,
    staleTime: Infinity,
  });
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    if (!data) {
      setUrl(null);
      return;
    }
    const objectUrl = URL.createObjectURL(data);
    setUrl(objectUrl);
    return () => URL.revokeObjectURL(objectUrl);
  }, [data]);
  return url;
}

export function Avatar({ url, name, size = 40 }: { url: string | null; name: string; size?: number }) {
  const initials = name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase())
    .join("");
  return url ? (
    <img className="avatar" src={url} alt={t("Photo de {name}", { name })} width={size} height={size} />
  ) : (
    <span className="avatar avatar-empty" style={{ width: size, height: size }} aria-hidden="true">
      {initials || "?"}
    </span>
  );
}

const MAX_BYTES = 3 * 1024 * 1024;

export function ProfilePhotoEditor({ userId, name }: { userId: number; name: string }) {
  const queryClient = useQueryClient();
  const url = useProfilePhoto(userId);
  const input = useRef<HTMLInputElement>(null);
  const [error, setError] = useState("");
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["photo", userId] });

  const upload = useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.append("photo", file);
      return put<{ message: string }>("/users/me/photo", form);
    },
    onSuccess: refresh,
  });
  const remove = useMutation({ mutationFn: () => del("/users/me/photo"), onSuccess: refresh });

  function onFile(file: File | undefined) {
    setError("");
    if (!file) return;
    if (file.size > MAX_BYTES) {
      setError(t("La photo dépasse 3 Mo."));
      return;
    }
    upload.mutate(file);
  }

  const failure = error || (upload.error instanceof Error ? upload.error.message : "");
  return (
    <div className="photo-editor">
      <Avatar url={url} name={name} size={96} />
      <div className="stack">
        <p className="muted">{t("JPEG, PNG ou WebP, 3 Mo maximum. Elle est recadrée en carré.")}</p>
        <input
          ref={input}
          type="file"
          accept="image/jpeg,image/png,image/webp"
          hidden
          aria-label={t("Choisir une photo")}
          onChange={(e) => {
            onFile(e.target.files?.[0]);
            e.target.value = "";
          }}
        />
        <div className="row">
          <Button type="button" variant="secondary" busy={upload.isPending} onClick={() => input.current?.click()}>
            {url ? t("Changer la photo") : t("Ajouter une photo")}
          </Button>
          {url ? (
            <Button type="button" variant="secondary" busy={remove.isPending} onClick={() => remove.mutate()}>
              {t("Retirer")}
            </Button>
          ) : null}
        </div>
        <Alert>{failure}</Alert>
      </div>
    </div>
  );
}
