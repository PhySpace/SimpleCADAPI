/** What the server says to a person (server: editor/words.py): English text with {{name}} slots, sent as `said` next to
 * the plain English (`error`, `info`, `working`).  The page looks the text up in its locale table and fills the slots;
 * a sentence the table does not know shows in English, its slots filled. */

import { t as translate } from "@/i18n";

export type Words = { text: string; vars?: Record<string, string> };
type Translate = (key: string, vars?: Record<string, string | number>) => string;

export function isWords(value: unknown): value is Words {
  return typeof value === "object" && value !== null && typeof (value as { text?: unknown }).text === "string";
}

/** *words* in the person's language (a plain string is shown through `t` too). */
export function say(t: Translate, words: string | Words): string {
  return typeof words === "string" ? t(words) : t(words.text, words.vars);
}

/** What a status message or a refused request says: its `said` translated, else its plain `field`, else nothing. */
export function saidIn(body: unknown, field: string, t: Translate = translate): string | null {
  if (typeof body !== "object" || body === null) return null;
  const record = body as Record<string, unknown>;
  if (isWords(record["said"])) return say(t, record["said"]);
  const plain = record[field];
  return typeof plain === "string" && plain ? plain : null;
}

/** The message of a refused request: what the server said, or the HTTP status. */
export function refusedMessage(body: unknown, response: { status: number; statusText: string }): string {
  return saidIn(body, "error") ?? `${response.status} ${response.statusText}`;
}

/** A refused request as an error: its message in the person's language, `plain` the server's English (for code that
 * recognises a known refusal by its words). */
export class Refusal extends Error {
  constructor(message: string, readonly plain: string) {
    super(message);
  }
}

export function refusal(body: unknown, response: { status: number; statusText: string }): Refusal {
  const plain = typeof body === "object" && body !== null ? (body as { error?: unknown }).error : undefined;
  return new Refusal(refusedMessage(body, response), typeof plain === "string" && plain ? plain : `${response.status} ${response.statusText}`);
}
