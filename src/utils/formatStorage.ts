/** Format size in GiB (backend sends binary): show as TB when >= 1024 to match Steam (e.g. 937.5 GB, 1.8 TB). */
export function formatStorageGb(gb: number): string {
  if (gb >= 1024) {
    const tb = gb / 1024;
    return tb % 1 === 0 ? `${tb} TB` : `${tb.toFixed(1)} TB`;
  }
  return gb % 1 === 0 ? `${gb} GB` : `${gb.toFixed(1)} GB`;
}

/** Format a number of bytes, in steps of 1000. */
export function formatSize(bytes: number): string {
  if (bytes >= 1e9) return `${(bytes / 1e9).toFixed(1)} GB`;
  if (bytes >= 1e6) return `${(bytes / 1e6).toFixed(0)} MB`;
  if (bytes >= 1e3) return `${(bytes / 1e3).toFixed(0)} KB`;
  return "0 KB";
}
