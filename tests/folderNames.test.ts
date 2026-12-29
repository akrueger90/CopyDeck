import assert from "node:assert/strict";
import test from "node:test";
import { cleanFolderName } from "../src/lib/folderNames.ts";

test("collections get the same folder names as in the backend", () => {
  // The same cases as in test_collection_names in test_game_folders.py
  for (const [name, folder] of [
    ["Couch", "Couch"], ["a/b:c", "a_b_c"], ["..", "_"], ["Dots. ", "Dots"], ["\x07?", "__"], ["  ", "_"],
  ]) assert.equal(cleanFolderName(name), folder);
});
