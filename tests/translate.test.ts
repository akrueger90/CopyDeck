import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import test from "node:test";
import ts from "typescript";
import { german } from "../src/lib/german.ts";
import { translate, translateMessage } from "../src/lib/translate.ts";

const root = new URL("..", import.meta.url);
const read = (path: string) => readFileSync(new URL(path, root), "utf8");
const placeholders = (text: string) => [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();

test("values are filled in, with or without a translation", () => {
  assert.equal(translate({ "Copy {name}": "{name} kopieren" }, "Copy {name}", { name: "$& {x}" }), "$& {x} kopieren");
  assert.equal(translate({}, "Copy {name}", { name: "A" }), "Copy A");
});

test("finished messages are recognised", () => {
  const de = (message: string) => translateMessage(german, message);
  assert.equal(de("The game is already there."), "Das Spiel ist schon dort.");
  assert.equal(de("Quest (2) is inside this folder too."), "Quest (2) liegt auch in diesem Ordner.");
  assert.equal(
    de("The game stays where it is. Not enough space: 3.0 GB needed, 1.0 GB free."),
    "Das Spiel bleibt, wo es ist. Nicht genug Platz: 3.0 GB benötigt, 1.0 GB frei.",
  );
  assert.equal(de("History is inside this folder too."), "History liegt auch in diesem Ordner.");
  assert.equal(de("RPG: Old: The game is already there."), "RPG: Old: Das Spiel ist schon dort.");
  assert.equal(
    de("Lutris uses the new folder now, but not everything could be finished. The drive isn't connected."),
    "Lutris benutzt jetzt den neuen Ordner, aber nicht alles konnte abgeschlossen werden. Das Laufwerk ist nicht angeschlossen.",
  );
  assert.equal(de("[Errno 5] Input/output error"), "[Errno 5] Input/output error");
});

test("translations have the same placeholders", () => {
  for (const [english, text] of Object.entries(german)) assert.deepEqual(placeholders(text), placeholders(english), english);
});

// Names, units and keys that are the same in every language, or never shown.
const SAME_EVERYWHERE = [
  /^(CopyDeck|\[Lutris\]|Home|Enter|Escape|BuildManageSubmenu|DeckyBackend)$/,
  /^(SteamApps|CompatData|ShaderCache|Workshop|Games|Games\/NonSteam)$/,
  /^App \{\}$/,
  /^\{\} [KMGT]B(\/s)?$/,
  /^<svg /,
];
const NEVER_SHOWN_IN = /^(style|className|key|layout|flow-children|childrenLayout|bottomSeparator|id|d|fill|stroke|viewBox)$/;
const NOT_SHOWN_BY =
  /^console\.|^(getSetting|setSetting|callable|call|addEventListener|removeEventListener)|querySelector|\.(includes|startsWith|endsWith|match|replace|split|test|indexOf|join)$/;

const translated = (node: ts.Node): boolean => ts.isCallExpression(node) && /^tm?$/.test(node.expression.getText());
const compared = (node: ts.Node): boolean =>
  ts.isBinaryExpression(node.parent) && /^[!=]==?$/.test(node.parent.operatorToken.getText());

function shown(node: ts.Node): boolean {
  if (compared(node)) return false;
  for (let parent = node.parent; parent; parent = parent.parent) {
    if (translated(parent) || ts.isImportDeclaration(parent) || ts.isTypeNode(parent)) return false;
    if (ts.isCallExpression(parent) && NOT_SHOWN_BY.test(parent.expression.getText())) return false;
    if (ts.isJsxAttribute(parent) && NEVER_SHOWN_IN.test(parent.name.getText())) return false;
    if (ts.isFunctionLike(parent) || ts.isJsxElement(parent)) break;
  }
  return true;
}

test("every text in the frontend is translated", () => {
  const files = readdirSync(new URL("src", root), { recursive: true, encoding: "utf8" })
    .filter((f) => /\.tsx?$/.test(f) && !/^lib[\\/](german|i18n|translate)\.ts$/.test(f));
  const missing: string[] = [];
  let count = 0;
  for (const file of files) {
    const source = ts.createSourceFile(file, read(`src/${file}`), ts.ScriptTarget.Latest, true, file.endsWith("x") ? ts.ScriptKind.TSX : ts.ScriptKind.TS);
    const report = (node: ts.Node, text: string) =>
      missing.push(`${file}:${source.getLineAndCharacterOfPosition(node.getStart()).line + 1}: ${text.replace(/\s+/g, " ").trim()}`);

    const needsGerman = (node: ts.Node): void => {
      if (translated(node)) return;
      if (ts.isStringLiteral(node) && !compared(node) && /[a-z]{2}/i.test(node.text)) {
        count++;
        if (!(node.text in german)) report(node, node.text);
      }
      ts.forEachChild(node, needsGerman);
    };

    const visit = (node: ts.Node): void => {
      if (translated(node)) (node as ts.CallExpression).arguments.slice(0, 1).forEach(needsGerman);
      const text = ts.isJsxText(node)
        ? node.text.trim()
        : ts.isStringLiteralLike(node)
          ? node.text
          : ts.isTemplateExpression(node) ? [node.head.text, ...node.templateSpans.map((span) => span.literal.text)].join("{}") : "";
      const readable = ts.isJsxText(node)
        ? /[a-z]{2}/i.test(text)
        : /^[A-Z][a-z]|[a-z]+ [a-z]+|\{\} [A-Za-z]{2}|[a-z]{3,} \{\}/.test(text) && !/^(#|rgba|\d+px|linear|cdeck|calc)|px |solid/.test(text);
      if (readable && shown(node) && !SAME_EVERYWHERE.some((same) => same.test(text))) report(node, text);
      ts.forEachChild(node, visit);
    };
    visit(source);
  }
  assert.deepEqual(missing, []);
  assert.ok(count > 500);
});

test("every error and stage from the backend is translated", () => {
  const pattern = /(?:"(?:error|stage)": |\["(?:error|stage)"\] = |\b(?:error|stage)=)f?"([^"]*[a-z]{2} [^"]*|[A-Z][a-z]+[^"]*)"/g;
  let count = 0;
  for (const [, message] of read("main.py").matchAll(pattern)) {
    count++;
    const finished = message.replace(/\{[^}]*\}/g, "X");
    if (/[a-z]{2}/.test(finished)) assert.notEqual(translateMessage(german, finished), finished, message);
  }
  assert.ok(count > 50);
});

test("every reason from the backend for whole game folders is translated", () => {
  const sources = ["main.py", ...["folder_tasks", "game_folders", "folder_moves", "lutris_config"].map((n) => `py_modules/${n}.py`)];
  const pattern = /(?:FolderError\(|LutrisConfigError\(|"reason": |reason=|"problem": |problem = |return )f?"([A-Z{][^"]* [^"]*[.{}a-z)])"/g;
  let count = 0;
  for (const source of sources) {
    const text = source === "main.py" ? read(source).split("# Whole game folders of Lutris games")[1].split("async def get_setting")[0] : read(source);
    for (const [, message] of text.matchAll(pattern)) {
      count++;
      const finished = message.replace(/\{[^}]*\}/g, "X");
      assert.notEqual(translateMessage(german, finished), finished, message);
    }
  }
  assert.ok(count > 25);
});
