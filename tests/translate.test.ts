import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import test from "node:test";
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

test("every text in the frontend is translated", () => {
  const files = readdirSync(new URL("src", root), { recursive: true, encoding: "utf8" }).filter((f) => /\.tsx?$/.test(f));
  let count = 0;
  for (const file of files) {
    for (const [, argument] of read(`src/${file}`).matchAll(/\bt\(((?:"(?:[^"\\]|\\.)*"|[^"(),])+)/g)) {
      for (const [, text] of argument.matchAll(/"((?:[^"\\]|\\.)*)"/g)) {
        count++;
        assert.ok(text in german || !/[A-Z<]/.test(text), `${file}: ${text}`);
      }
    }
  }
  assert.ok(count > 200);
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
