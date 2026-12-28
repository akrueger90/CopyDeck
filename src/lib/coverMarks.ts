import { findSP } from "@decky/ui";
import { hasMarkedCovers, isUnavailable, subscribe } from "./unavailableGames";

// Marks the covers of unavailable games. Steam has no way to add something to a
// cover, so this sets an attribute on the element around the cover image and
// draws the mark with CSS. No elements are added to the ones React manages.

const MARK = "data-copydeck-unavailable";
const STYLE_ID = "copydeck-cover-marks";
const SCAN_INTERVAL_MS = 250;
const ATTACH_RETRY_MS = 2000;

// The eAssetType values Steam uses for upright and wide covers
const COVER_TYPES = [0, 3];

const ICON = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="white" stroke-width="2" stroke-linecap="round">
<rect x="3" y="8" width="18" height="8" rx="2"/><path d="M17 12h.01"/><path d="M4 21 20 3" stroke="#111" stroke-width="5"/><path d="M4 21 20 3"/></svg>`;

const STYLE = `
[${MARK}]::after {
  content: ""; position: absolute; z-index: 5; top: 6px; right: 6px;
  width: 28px; height: 28px; border-radius: 6px; pointer-events: none;
  background: rgba(0, 0, 0, 0.8) url("data:image/svg+xml,${encodeURIComponent(ICON)}") center / 20px no-repeat;
}
[${MARK}="static"] { position: relative; }`;

/** The appid of the game an image is the cover of, from the props of Steam's cover component. */
function coverAppid(img: Element): number | undefined {
  const key = Object.keys(img).find((k) => k.startsWith("__reactFiber$"));
  let fiber = key ? (img as any)[key] : null;
  for (let i = 0; fiber && i < 8; i++, fiber = fiber.return) {
    const props = fiber.memoizedProps;
    if (props?.eAssetType === undefined) continue;
    return COVER_TYPES.includes(props.eAssetType) ? props.app?.appid : undefined;
  }
  return undefined;
}

function scan(doc: Document) {
  const marked = new Set<Element>();
  if (hasMarkedCovers()) {
    doc.querySelectorAll("img").forEach((img) => {
      const cover = img.parentElement;
      const appid = cover && coverAppid(img);
      if (!cover || !appid || !isUnavailable(appid)) return;
      marked.add(cover);
      if (cover.hasAttribute(MARK)) return;
      const position = doc.defaultView?.getComputedStyle(cover).position;
      cover.setAttribute(MARK, position === "static" ? "static" : "");
    });
  }
  doc.querySelectorAll(`[${MARK}]`).forEach((el) => {
    if (!marked.has(el)) el.removeAttribute(MARK);
  });
}

export function startCoverMarks(): () => void {
  let doc: Document | undefined;
  let observer: MutationObserver | undefined;
  let scanTimer: ReturnType<typeof setTimeout> | undefined;

  const detach = () => {
    observer?.disconnect();
    observer = undefined;
    doc?.getElementById(STYLE_ID)?.remove();
    doc?.querySelectorAll(`[${MARK}]`).forEach((el) => el.removeAttribute(MARK));
    doc = undefined;
  };

  const scheduleScan = () => {
    scanTimer ??= setTimeout(() => {
      scanTimer = undefined;
      try {
        if (doc) scan(doc);
      } catch (e) {
        console.error("CopyDeck: could not mark covers", e);
        detach();
      }
    }, SCAN_INTERVAL_MS);
  };

  // Steam's window may not exist yet when the plugin loads, and is replaced
  // when switching between modes.
  const update = () => {
    const current = hasMarkedCovers() ? findSP()?.document : undefined;
    if (current !== doc) {
      detach();
      if (current?.body) {
        doc = current;
        const style = doc.createElement("style");
        style.id = STYLE_ID;
        style.textContent = STYLE;
        doc.head.appendChild(style);
        observer = new MutationObserver(scheduleScan);
        observer.observe(doc.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["src"] });
      }
    }
    if (doc) scheduleScan();
  };

  const safeUpdate = () => {
    try {
      update();
    } catch (e) {
      console.error("CopyDeck: could not watch covers", e);
    }
  };
  const unsubscribe = subscribe(safeUpdate);
  const retry = setInterval(() => {
    if (hasMarkedCovers()) safeUpdate();
  }, ATTACH_RETRY_MS);

  return () => {
    unsubscribe();
    clearInterval(retry);
    clearTimeout(scanTimer);
    detach();
  };
}
