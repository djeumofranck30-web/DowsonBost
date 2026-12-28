import type { Contract, Status } from "../lib/trial";

export type StepCode = "contract" | "papers" | "people" | "goals" | "payslip" | "health" | "talk" | "decision";

export interface Mood {
  day: string;
  /** From 1, very hard, to 5, very good. */
  mood: number;
  note: string;
}

export interface NewJobForm {
  title: string;
  company: string;
  contract: Contract;
  status: Status;
  started_on: string;
  contract_end: string;
  /** "" when there is none, or when the person does not know it. */
  trial_end: string;
  remind: boolean;
}

export interface NewJob extends NewJobForm {
  steps: StepCode[];
  moods: Mood[];
  ending: "" | "kept" | "stopped";
}

/** Home page: without a first day, an accepted offer whose trial period is not followed yet. */
export type NewJobSummary = Pick<NewJob, "title" | "company" | "started_on" | "trial_end" | "moods">;
