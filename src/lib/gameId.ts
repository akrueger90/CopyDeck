/**
 * The appid in the id that Steam reports for a launch. For Steam games that is
 * the appid itself, for shortcuts a 64-bit number with the appid in its upper half.
 */
export function appidFromGameId(gameId: string | number): number {
  const id = BigInt(gameId);
  return Number(id > 0xffffffffn ? id >> 32n : id);
}
