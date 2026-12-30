import { Menu, MenuItem, showContextMenu } from "@decky/ui";
import { driveName } from "../lib/driveName";
import { t } from "../lib/i18n";
import { type Drive } from "../utils/backendApi";
import { formatStorageGb } from "../utils/formatStorage";

/** Let the user pick one of these drives. */
export const showDriveMenu = (label: string, drives: Drive[], onSelect: (drive: Drive) => void) =>
  showContextMenu(
    <Menu label={label} cancelText={t("Back")}>
      {drives.map((drive) => (
        <MenuItem key={drive.path} onSelected={() => onSelect(drive)}>
          {driveName(drive)}
          <span style={{ color: "#888", marginLeft: 16 }}>{t("{size} free", { size: formatStorageGb(drive.free_gb) })}</span>
        </MenuItem>
      ))}
    </Menu>,
    window,
  );
