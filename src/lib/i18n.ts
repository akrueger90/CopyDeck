import { german } from "./german";
import { translate, translateMessage, type Dictionary, type Values } from "./translate";

// CopyDeck follows Steam's language. English texts are the keys, so a text
// without a translation simply stays English.

const languages: Record<string, Dictionary> = { de: german };

function dictionary(): Dictionary {
  try {
    const locale: string = (window as any).LocalizationManager?.m_rgLocalesToUse?.[0] ?? navigator.language;
    return languages[locale.toLowerCase().split("-")[0]] ?? {};
  } catch {
    return {};
  }
}

/** A text in Steam's language. Placeholders such as {name} are filled in from values. */
export const t = (text: string, values?: Values): string => translate(dictionary(), text, values);

/** A finished message from the backend in Steam's language. */
export const tm = (message: string): string => translateMessage(dictionary(), message);
