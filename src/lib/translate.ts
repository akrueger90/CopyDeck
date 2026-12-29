/** Texts by their English original. Both may hold {placeholders}. */
export type Dictionary = Record<string, string>;
export type Values = Record<string, string | number>;

const PLACEHOLDER = /\{(\w+)\}/g;

const fill = (text: string, values: Values): string =>
  text.replace(PLACEHOLDER, (all, name) => (name in values ? String(values[name]) : all));

/** The translation of a text, or the text itself if there is none. */
export const translate = (dictionary: Dictionary, text: string, values: Values = {}): string =>
  fill(dictionary[text] ?? text, values);

const patterns = new WeakMap<Dictionary, { names: string[]; regex: RegExp; text: string }[]>();

function patternsOf(dictionary: Dictionary) {
  let found = patterns.get(dictionary);
  if (!found) {
    const literalLength = (text: string) => text.replace(PLACEHOLDER, "").length;
    found = Object.keys(dictionary)
      .filter((key) => key.search(PLACEHOLDER) >= 0)
      .sort((a, b) => literalLength(b) - literalLength(a))
      .map((key) => ({
        names: [...key.matchAll(PLACEHOLDER)].map((match) => match[1]),
        regex: new RegExp(
          `^${key.split(PLACEHOLDER).map((part, i) => (i % 2 ? "([^]+)" : part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))).join("")}$`,
        ),
        text: dictionary[key],
      }));
    patterns.set(dictionary, found);
  }
  return found;
}

/** Translate a finished English message, such as one from the backend, in which values are filled in already. */
export function translateMessage(dictionary: Dictionary, message: string): string {
  if (message in dictionary) return dictionary[message];
  for (const { names, regex, text } of patternsOf(dictionary)) {
    const match = regex.exec(message);
    if (match) {
      // Only {error} holds a message itself. Other values are names and paths, which stay as they are.
      const value = (name: string, found: string) => (name === "error" ? translateMessage(dictionary, found) : found);
      return fill(text, Object.fromEntries(names.map((name, i) => [name, value(name, match[i + 1])])));
    }
  }
  return message;
}
