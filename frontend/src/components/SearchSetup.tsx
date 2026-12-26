import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { patch } from "../api/client";
import { profilePayload, searchAreaFromUser, validateSearchArea } from "../api/profile";
import type { User } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { t } from "../i18n";
import { AreaPicker, useCountrySchemas } from "./AreaPicker";
import { SearchFields, searchValuesFrom } from "./SearchFields";
import { Alert, Button, Card } from "./ui";

/** Asked once, before the first analysis: the account was created without it. */
export function SearchSetup({ user }: { user: User }) {
  const { setUser } = useAuth();
  const queryClient = useQueryClient();
  const [search, setSearch] = useState(() => searchValuesFrom(user));
  const [area, setArea] = useState(() => searchAreaFromUser(user));
  const schemas = useCountrySchemas(area.countries);
  const [error, setError] = useState("");
  const save = useMutation({
    mutationFn: () => patch<{ user: User }>("/users/me", profilePayload(user, { ...search, area })),
    onSuccess: (res) => {
      setUser(res.user);
      queryClient.invalidateQueries({ queryKey: ["workspace"] });
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    const problem = validateSearchArea(area, schemas);
    setError(problem ?? "");
    if (!problem) save.mutate();
  }

  return (
    <Card title={t("Que cherchez-vous ?")} voice="setup">
      <form className="stack" onSubmit={submit}>
        <p className="muted">{t("Une seule fois, pour trouver les bonnes offres. Vous pourrez tout changer dans votre profil.")}</p>
        <SearchFields value={search} onChange={setSearch} />
        <AreaPicker value={area} onChange={setArea} />
        <Alert>{error || (save.error instanceof Error ? save.error.message : "")}</Alert>
        <div>
          <Button type="submit" busy={save.isPending}>
            {t("Continuer")}
          </Button>
        </div>
      </form>
    </Card>
  );
}
