"""Reading Steam's list of non-Steam games (shortcuts.vdf, a binary format)."""
import struct
from pathlib import Path
from typing import Any, Dict, List


def read_all(home: Path) -> List[Dict[str, Any]]:
    """The shortcuts of every Steam account, as { appid, name, exe, start_dir, launch_options }."""
    shortcuts, seen = [], set()
    for steam in (home / ".steam" / "steam", home / ".local" / "share" / "Steam"):
        for path in sorted(steam.glob("userdata/*/config/shortcuts.vdf")):
            real = path.resolve()
            if real in seen:
                continue
            seen.add(real)
            try:
                shortcuts += parse(path.read_bytes())
            except (OSError, ValueError, IndexError, struct.error):
                continue
    return shortcuts


def parse(data: bytes) -> List[Dict[str, Any]]:
    root, _ = _read_map(data, 0)
    entries = {k.lower(): v for k, v in root.items()}.get("shortcuts", {})
    result = []
    for entry in entries.values():
        # The case of the keys depends on which program wrote the file
        entry = {k.lower(): v for k, v in entry.items()}
        if "appid" not in entry:
            continue
        result.append({
            "appid": entry["appid"],
            "name": entry.get("appname", ""),
            "exe": entry.get("exe", "").strip('"'),
            "start_dir": entry.get("startdir", "").strip('"'),
            "launch_options": entry.get("launchoptions", ""),
        })
    return result


def _read_text(data: bytes, pos: int):
    end = data.index(b"\0", pos)
    return data[pos:end].decode("utf-8", errors="replace"), end + 1


def _read_map(data: bytes, pos: int):
    result: Dict[str, Any] = {}
    while pos < len(data) and data[pos] != 8:  # 8 ends a map
        kind = data[pos]
        key, pos = _read_text(data, pos + 1)
        if kind == 0:
            result[key], pos = _read_map(data, pos)
        elif kind == 1:
            result[key], pos = _read_text(data, pos)
        elif kind == 2:
            result[key] = struct.unpack_from("<I", data, pos)[0]
            pos += 4
        else:
            raise ValueError(f"unknown field type {kind}")
    return result, pos + 1
