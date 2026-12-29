import { Menu, MenuItem, showContextMenu } from "@decky/ui";
import { type Drive } from "../utils/backendApi";
import { formatStorageGb } from "../utils/formatStorage";

/** Let the user pick one of these drives. */
export const showDriveMenu = (label: string, drives: Drive[], onSelect: (drive: Drive) => void) =>
  showContextMenu(
    <Menu label={label} cancelText="Back">
      {drives.map((drive) => (
        <MenuItem key={drive.path} onSelected={() => onSelect(drive)}>
          {drive.label}
          <span style={{ color: "#888", marginLeft: 16 }}>{formatStorageGb(drive.free_gb)} free</span>
        </MenuItem>
      ))}
    </Menu>,
    window,
  );
