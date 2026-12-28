import type { HiringQuestion, QuestionKind, SkillsTest } from "../api/company";
import { msg, t } from "../i18n";
import { Button, Checkbox, Field, FoldCard, Select, TextArea, TextInput } from "./ui";

const MAX_QUESTIONS = 5;
const MAX_TEST = 10;
const MAX_OPTIONS = 6;
const KINDS: Record<QuestionKind, string> = { yesno: msg("Oui ou non"), choice: msg("Choix dans une liste"), text: msg("Réponse libre") };
const TIMES = [0, 5, 10, 15, 20, 30, 45, 60];

/** Lines of possible answers. The last one, empty, is there to write a new one. */
function Options({ label, value, onChange }: { label: string; value: string[]; onChange: (options: string[]) => void }) {
  return (
    <Field label={label} hint={t("Une réponse par ligne, {count} au maximum.", { count: MAX_OPTIONS })}>
      <TextArea
        rows={3}
        required
        value={value.join("\n")}
        onChange={(e) => onChange(e.target.value.split("\n").slice(0, MAX_OPTIONS))}
      />
    </Field>
  );
}

const filled = (options: string[]) => options.map((option) => option.trim()).filter(Boolean);

/** Questions a candidate answers when applying. The answers inform: they refuse nobody. */
export function QuestionsCard({ value, onChange }: { value: HiringQuestion[]; onChange: (questions: HiringQuestion[]) => void }) {
  const set = (at: number, change: Partial<HiringQuestion>) => onChange(value.map((one, index) => (index === at ? { ...one, ...change } : one)));
  return (
    <FoldCard title={t("Questions aux candidats")} summary={t("Facultatif")} open={value.length > 0}>
      <div className="stack">
        <p className="muted small">
          {t("Facultatif. Le candidat y répond en postulant : permis, horaires, date de début. Vous voyez d'un coup d'œil les réponses différentes de celle que vous attendez. Personne n'est refusé automatiquement.")}
        </p>
        {value.map((question, index) => (
          <fieldset className="question-form stack" key={index}>
            <legend>{t("Question {number}", { number: index + 1 })}</legend>
            <Field label={t("Votre question")}>
              <TextInput required maxLength={300} value={question.text} placeholder={t("ex. Avez-vous le permis B ?")} onChange={(e) => set(index, { text: e.target.value })} />
            </Field>
            <div className="grid-2">
              <Field label={t("Type de réponse")}>
                <Select value={question.kind} onChange={(e) => set(index, { kind: e.target.value as QuestionKind, expected: [] })}>
                  {Object.entries(KINDS).map(([kind, label]) => (
                    <option key={kind} value={kind}>
                      {t(label)}
                    </option>
                  ))}
                </Select>
              </Field>
              {question.kind === "text" ? null : (
                <Field label={t("Réponse attendue (facultatif)")} hint={t("Le candidat ne la voit pas.")}>
                  <Select value={question.expected[0] ?? ""} onChange={(e) => set(index, { expected: e.target.value ? [e.target.value] : [] })}>
                    <option value="">{t("Aucune en particulier")}</option>
                    {question.kind === "yesno" ? (
                      <>
                        <option value="yes">{t("Oui")}</option>
                        <option value="no">{t("Non")}</option>
                      </>
                    ) : (
                      filled(question.options).map((option) => <option key={option}>{option}</option>)
                    )}
                  </Select>
                </Field>
              )}
            </div>
            {question.kind === "choice" ? <Options label={t("Réponses possibles")} value={question.options} onChange={(options) => set(index, { options })} /> : null}
            <Checkbox label={t("Réponse obligatoire")} checked={question.required} onChange={(e) => set(index, { required: e.target.checked })} />
            <div>
              <button type="button" className="link-button" onClick={() => onChange(value.filter((_, at) => at !== index))}>
                {t("Retirer cette question")}
              </button>
            </div>
          </fieldset>
        ))}
        {value.length < MAX_QUESTIONS ? (
          <div>
            <Button type="button" variant="secondary" onClick={() => onChange([...value, { text: "", kind: "yesno", options: [], expected: [], required: true }])}>
              {t("Ajouter une question")}
            </Button>
          </div>
        ) : null}
      </div>
    </FoldCard>
  );
}

/** Multiple choice, timed by the server, taken once after the application. */
export function TestCard({ value, onChange }: { value: SkillsTest; onChange: (test: SkillsTest) => void }) {
  const { questions } = value;
  const set = (at: number, change: Partial<SkillsTest["questions"][number]>) =>
    onChange({ ...value, questions: questions.map((one, index) => (index === at ? { ...one, ...change } : one)) });
  return (
    <FoldCard title={t("Test de compétences")} summary={t("Facultatif")} open={questions.length > 0}>
      <div className="stack">
        <p className="muted small">
          {t("Facultatif. Un court questionnaire à choix multiples que le candidat passe une seule fois, après avoir postulé. Vous lisez son résultat dans son dossier.")}
        </p>
        {questions.length ? (
          <Field label={t("Durée")} hint={t("Un candidat peut demander un tiers de temps en plus, en cas de handicap par exemple. Vous n'en êtes pas informé.")}>
            <Select value={value.minutes} onChange={(e) => onChange({ ...value, minutes: Number(e.target.value) })}>
              {TIMES.map((minutes) => (
                <option key={minutes} value={minutes}>
                  {minutes ? t("{count} minutes", { count: minutes }) : t("Sans limite de temps")}
                </option>
              ))}
            </Select>
          </Field>
        ) : null}
        {questions.map((question, index) => (
          <fieldset className="question-form stack" key={index}>
            <legend>{t("Question {number}", { number: index + 1 })}</legend>
            <Field label={t("Énoncé")}>
              <TextArea rows={2} required maxLength={1000} value={question.text} onChange={(e) => set(index, { text: e.target.value })} />
            </Field>
            <Options label={t("Réponses possibles")} value={question.options} onChange={(options) => set(index, { options })} />
            <Field label={t("Bonne réponse")}>
              <Select required value={question.answer} onChange={(e) => set(index, { answer: e.target.value })}>
                <option value="">{t("À choisir")}</option>
                {filled(question.options).map((option) => (
                  <option key={option}>{option}</option>
                ))}
              </Select>
            </Field>
            <div>
              <button type="button" className="link-button" onClick={() => onChange({ ...value, questions: questions.filter((_, at) => at !== index) })}>
                {t("Retirer cette question")}
              </button>
            </div>
          </fieldset>
        ))}
        {questions.length < MAX_TEST ? (
          <div>
            <Button
              type="button"
              variant="secondary"
              onClick={() => onChange({ minutes: questions.length ? value.minutes : 10, questions: [...questions, { text: "", options: [], answer: "" }] })}
            >
              {questions.length ? t("Ajouter une question") : t("Créer un test")}
            </Button>
          </div>
        ) : null}
      </div>
    </FoldCard>
  );
}
