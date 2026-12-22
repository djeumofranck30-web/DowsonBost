import { useQueryClient } from "@tanstack/react-query";
import { LANGUAGES, setLanguage, useLanguage, type Language } from "../i18n";
import { Select } from "./ui";

/** Language of the interface. */
export function LanguageSelect() {
  const queryClient = useQueryClient();
  const language = useLanguage();

  async function change(next: Language) {
    await setLanguage(next);
    // Lists whose labels come translated from the server.
    queryClient.invalidateQueries({ queryKey: ["meta"] });
  }

  return (
    <Select aria-label="Langue / Language" value={language} onChange={(e) => void change(e.target.value as Language)}>
      {LANGUAGES.map(({ value, label }) => (
        <option key={value} value={value}>
          {label}
        </option>
      ))}
    </Select>
  );
}
