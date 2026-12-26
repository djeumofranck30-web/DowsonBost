import type { Language } from "../i18n";

/** One recorded sentence: its sound, and when each of its words starts (in seconds). */
export interface Line {
  file: string;
  text: string;
  at: number[];
  end: number;
}

/** The recorded sentences of a language, by their French text. */
export type Book = Record<string, Line>;

const BOOKS = import.meta.glob<Book>("./lines/*.json", { import: "default" });

export async function openBook(language: Language): Promise<Book> {
  return BOOKS[`./lines/${language}.json`]();
}

/** The name of the file changes with its content, so browsers keep it (see public/assets/voice). */
export const soundUrl = (language: Language, line: Line) => `${import.meta.env.BASE_URL}assets/voice/${language}/${line.file}.mp3`;

/** Words as they are lit. Same rule as in scripts/voice/record.py: a lone punctuation mark goes with the word before it. */
export const wordsOf = (text: string): string[] => text.match(/\S+(?:\s+[^\p{L}\p{N}_\s]+(?=\s|$))*/gu) ?? [];

/** A word lights up just before it is heard rather than just after: the eye forgives that more easily. */
const LEAD = 0.06;

/** Which word is being said at this moment of the sound; -1 before the first one. */
export function wordAt(line: Line, time: number): number {
  let word = -1;
  while (word + 1 < line.at.length && line.at[word + 1] <= time + LEAD) word++;
  return word;
}
