interface SteamCollection {
  displayName: string;
  bIsEditable: boolean;
  bIsDynamic: boolean;
  apps: { has(appid: number): boolean };
}

/**
 * Names of the user's own collections that hold one of these games, or null if
 * Steam's collections can't be read. Dynamic collections are left out: Steam
 * fills them by itself, so they can change at any time.
 */
export function getCollectionNames(appids: string[]): string[] | null {
  try {
    const collections = (window as any).collectionStore?.userCollections as SteamCollection[] | undefined;
    if (!collections) return null;
    return [...collections]
      .filter((c) => c.bIsEditable && !c.bIsDynamic && appids.some((id) => c.apps.has(Number(id))))
      .map((c) => c.displayName);
  } catch (e) {
    console.error("CopyDeck: could not read Steam's collections", e);
    return null;
  }
}
