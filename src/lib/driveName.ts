import type { Drive } from "../utils/backendApi";
import { t } from "./i18n";

/** A drive's label to show. Labels of external drives are the user's own and stay as they are. */
export const driveName = (drive: Pick<Drive, "is_internal" | "label">): string =>
  drive.is_internal ? t(drive.label) : drive.label;
