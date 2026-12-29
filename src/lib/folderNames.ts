/** A collection's name as a folder name. The same as clean_name in the backend's game_folders.py. */
export function cleanFolderName(name: string): string {
  const clean = name.replace(/[\x00-\x1f\x7f/\\:*?"<>|]/g, "_").trim().replace(/[. ]+$/, "");
  return clean || "_";
}
