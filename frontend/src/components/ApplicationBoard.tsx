import { useState } from "react";
import type { ApplicationEntry, Option } from "../api/types";
import { t } from "../i18n";
import { ScoreBadge } from "./Score";
import { StatusSelect, useStatusChange } from "./StatusSelect";
import { Alert } from "./ui";

/** Applications in one column per status. A card is moved with the mouse, or with its list on a phone. */
export function ApplicationBoard({ applications, statuses }: { applications: ApplicationEntry[]; statuses: Option[] }) {
  const [dragged, setDragged] = useState<ApplicationEntry | null>(null);
  const [over, setOver] = useState("");
  const change = useStatusChange();

  function drop(next: string) {
    if (dragged && dragged.application_status !== next) {
      change.mutate({ resultId: dragged.result_id, status: dragged.application_status, notes: dragged.notes, next });
    }
    setDragged(null);
    setOver("");
  }

  return (
    <>
      <Alert>{change.error instanceof Error ? change.error.message : ""}</Alert>
      <div className={`board ${dragged ? "board-moving" : ""}`}>
        {statuses.map(({ value, label }) => {
          const cards = applications.filter((entry) => entry.application_status === value);
          return (
            <section
              key={value}
              className={`board-column status-${value} ${over === value ? "board-over" : ""}`}
              aria-label={label}
              onDragOver={(event) => {
                if (!dragged) return;
                event.preventDefault();
                setOver(value);
              }}
              onDrop={(event) => {
                event.preventDefault();
                drop(value);
              }}
            >
              <h3>
                {label} <span key={cards.length}>{cards.length}</span>
              </h3>
              {cards.map((entry) => (
                <article
                  key={entry.result_id}
                  className={`board-card ${dragged?.result_id === entry.result_id ? "board-dragged" : ""}`}
                  draggable
                  onDragStart={(event) => {
                    event.dataTransfer.effectAllowed = "move";
                    event.dataTransfer.setData("text/plain", entry.job.title);
                    setDragged(entry);
                  }}
                  onDragEnd={() => {
                    setDragged(null);
                    setOver("");
                  }}
                >
                  <h4 id={`board-${entry.result_id}`}>{entry.job.title || t("Offre")}</h4>
                  <div className="board-line">
                    <p className="muted small">{entry.job.company}</p>
                    {entry.match.score_pending ? null : <ScoreBadge score={entry.score} />}
                  </div>
                  <StatusSelect resultId={entry.result_id} status={entry.application_status} notes={entry.notes} describedBy={`board-${entry.result_id}`} />
                </article>
              ))}
            </section>
          );
        })}
      </div>
    </>
  );
}
