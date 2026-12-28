export interface PracticeLine {
  id: number;
  /** « result:12 », « offer:4 » or « job »: simulations of the same offer are compared. */
  source: string;
  title: string;
  company: string;
  score: number | null;
  finished_at: string;
}

export interface Practice extends PracticeLine {
  /** Of the questions and of the advice. */
  language: string;
  created_at: string;
  /** The prepared answer only comes with the review. */
  questions: Array<{ question: string; advice: string; answer?: string }>;
  answers: string[];
  review: {
    /** Marks out of 5, 0 for a question left out. */
    answers: Array<{ mark: number; good: string; advice: string; better: string }>;
    summary: string;
    priorities: string[];
  } | null;
}

export type PracticeStart = { result_id: number } | { offer_id: number } | { title: string } | { again: number };
