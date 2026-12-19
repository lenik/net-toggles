#!/usr/bin/env python3
# Copyright (C) 2026 Lenik <net-toggles@bodz.net>
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Shared helpers for routetoggle: i18n, route(8) parsing, and mask-file I/O.

from __future__ import annotations

import gettext
import locale
import os
import re
import subprocess
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Iterable, Sequence

TEXT_DOMAIN = "net-toggles"
DEFAULT_MASK_FILE = "/etc/route.mask"
ROUTE_BIN = os.environ.get("ROUTETOGGLE_ROUTE", "route")

_HEADER_RE = re.compile(r"^Destination\s+Gateway\s+Genmask\b", re.I)


def init_i18n(argv0: str) -> gettext.NullTranslations:
    locale.setlocale(locale.LC_ALL, "")

    localedir = os.environ.get("NET_TOGGLES_LOCALEDIR")
    if not localedir and "/" in argv0:
        build_po = Path(argv0).resolve().parent / "po"
        if build_po.is_dir():
            localedir = str(build_po)

    trans = gettext.translation(TEXT_DOMAIN, localedir=localedir, fallback=True)
    trans.install()
    return trans


@dataclass(frozen=True)
class RouteEntry:
    destination: str
    gateway: str
    genmask: str
    flags: str
    metric: str = "0"
    iface: str = ""
    ref: str = "0"
    use: str = "0"
    mss: str = ""
    window: str = ""
    irtt: str = ""
    extras: dict[str, str] = field(default_factory=dict)

    def key(self) -> tuple[str, str, str, str, str]:
        return (
            _norm_dest(self.destination),
            _norm_gw(self.gateway),
            self.genmask,
            self.metric,
            self.iface,
        )

    def order_key(self) -> tuple[str, str, str, str]:
        """Identity used to keep list position across enable/disable."""
        return (
            _norm_dest(self.destination),
            _norm_gw(self.gateway),
            self.genmask,
            self.iface,
        )

    def display_row(self) -> tuple[str, str, str, str, str, str]:
        return (
            self.destination,
            self.gateway,
            self.genmask,
            self.flags,
            self.metric,
            self.iface,
        )

    def with_metric(self, metric: str) -> RouteEntry:
        return replace(self, metric=str(metric))

    def with_genmask(self, genmask: str) -> RouteEntry:
        return replace(self, genmask=genmask)

    def to_mask_line(self) -> str:
        return "\t".join(
            [
                self.destination,
                self.gateway,
                self.genmask,
                self.flags,
                self.metric,
                self.iface,
            ]
        )

    @classmethod
    def from_mask_fields(cls, fields: Sequence[str]) -> RouteEntry:
        if len(fields) < 6:
            raise ValueError(f"mask line needs at least 6 fields, got {len(fields)}")
        return cls(
            destination=fields[0],
            gateway=fields[1],
            genmask=fields[2],
            flags=fields[3],
            metric=fields[4],
            iface=fields[5],
        )


def _norm_dest(dest: str) -> str:
    if dest in ("default", "0.0.0.0", "0"):
        return "0.0.0.0"
    return dest


def _norm_gw(gw: str) -> str:
    if gw in ("*", "-", ""):
        return "0.0.0.0"
    return gw


def _is_host_route(entry: RouteEntry) -> bool:
    return "H" in entry.flags or entry.genmask == "255.255.255.255"


def genmask_to_prefix(genmask: str) -> int | None:
    """Convert dotted IPv4 netmask to prefix length, or None if invalid."""
    parts = genmask.split(".")
    if len(parts) != 4:
        return None
    try:
        octets = [int(p) for p in parts]
    except ValueError:
        return None
    if any(o < 0 or o > 255 for o in octets):
        return None
    bits = 0
    seen_zero = False
    for o in octets:
        for i in range(7, -1, -1):
            bit = (o >> i) & 1
            if bit:
                if seen_zero:
                    return None
                bits += 1
            else:
                seen_zero = True
    return bits


def prefix_to_genmask(prefix: int) -> str:
    if prefix < 0 or prefix > 32:
        raise ValueError(f"prefix out of range: {prefix}")
    mask = (0xFFFFFFFF << (32 - prefix)) & 0xFFFFFFFF if prefix else 0
    return ".".join(str((mask >> shift) & 0xFF) for shift in (24, 16, 8, 0))


def format_genmask(genmask: str, cidr: bool) -> str:
    if not cidr:
        return genmask
    prefix = genmask_to_prefix(genmask)
    if prefix is None:
        return genmask
    return f"/{prefix}"


def shift_genmask(genmask: str, delta: int) -> str | None:
    """Shift prefix length by delta ([ = -1, ] = +1). None if not possible."""
    prefix = genmask_to_prefix(genmask)
    if prefix is None:
        return None
    new_prefix = prefix + delta
    if new_prefix < 0 or new_prefix > 32:
        return None
    return prefix_to_genmask(new_prefix)


def parse_route_table(text: str) -> list[RouteEntry]:
    """Parse `route` display output into entries."""
    lines = text.splitlines()
    header_idx = -1
    columns: list[str] = []
    for i, line in enumerate(lines):
        if _HEADER_RE.match(line.strip()):
            header_idx = i
            columns = line.split()
            break
    if header_idx < 0 or not columns:
        return []

    col_index = {name.lower(): idx for idx, name in enumerate(columns)}
    required = ("destination", "gateway", "genmask", "flags")
    for name in required:
        if name not in col_index:
            return []

    entries: list[RouteEntry] = []
    for line in lines[header_idx + 1 :]:
        raw = line.strip()
        if not raw or raw.startswith("Kernel "):
            continue
        parts = raw.split()
        if len(parts) < len(columns):
            continue
        # Trailing iface (and similar) may be last; take first N-1 fixed then rest join? 
        # route output is whitespace-separated with fixed column count.
        if len(parts) > len(columns):
            # Merge overflow into last column (iface names shouldn't have spaces).
            parts = parts[: len(columns) - 1] + [" ".join(parts[len(columns) - 1 :])]
        def get(name: str, default: str = "") -> str:
            idx = col_index.get(name)
            if idx is None or idx >= len(parts):
                return default
            return parts[idx]

        entries.append(
            RouteEntry(
                destination=get("destination"),
                gateway=get("gateway"),
                genmask=get("genmask"),
                flags=get("flags"),
                metric=get("metric", "0"),
                iface=get("iface"),
                ref=get("ref", "0"),
                use=get("use", "0"),
                mss=get("mss"),
                window=get("window"),
                irtt=get("irtt"),
            )
        )
    return entries


def load_mask_file(path: str | Path) -> list[RouteEntry]:
    p = Path(path)
    if not p.is_file():
        return []
    entries: list[RouteEntry] = []
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        fields = s.split()
        try:
            entries.append(RouteEntry.from_mask_fields(fields))
        except ValueError:
            continue
    return entries


def save_mask_file(path: str | Path, entries: Iterable[RouteEntry]) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# routetoggle mask file — disabled routes",
        "# Destination Gateway Genmask Flags Metric Iface",
    ]
    for e in entries:
        lines.append(e.to_mask_line())
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    tmp.replace(p)


def build_route_show_cmd(route_opts: Sequence[str]) -> list[str]:
    return [ROUTE_BIN, *route_opts]


def build_route_mod_cmd(action: str, entry: RouteEntry, route_opts: Sequence[str]) -> list[str]:
    """Build `route add|del ...` for a stored entry."""
    cmd = [ROUTE_BIN]
    # Family / table selectors that apply to add/del: -F/-C are display-oriented;
    # pass -A/-4/-6 if present in opts later. Keep verbose if requested.
    for opt in route_opts:
        if opt in ("-v", "--verbose"):
            cmd.append("-v")
    cmd.append(action)
    cmd.append("-host" if _is_host_route(entry) else "-net")
    dest = entry.destination
    if dest == "0.0.0.0":
        dest = "default"
    cmd.append(dest)
    if not _is_host_route(entry) and entry.genmask:
        cmd.extend(["netmask", entry.genmask])
    gw = _norm_gw(entry.gateway)
    if gw != "0.0.0.0":
        cmd.extend(["gw", entry.gateway if entry.gateway not in ("*", "-") else gw])
    if entry.metric != "":
        cmd.extend(["metric", entry.metric])
    if entry.iface:
        cmd.extend(["dev", entry.iface])
    return cmd


def run_route_show(route_opts: Sequence[str]) -> tuple[list[RouteEntry], str]:
    cmd = build_route_show_cmd(route_opts)
    proc = subprocess.run(
        cmd,
        check=False,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip() or f"exit {proc.returncode}"
        raise OSError(f"{' '.join(cmd)}: {err}")
    text = proc.stdout
    return parse_route_table(text), text


def run_route_mod(action: str, entry: RouteEntry, route_opts: Sequence[str]) -> None:
    cmd = build_route_mod_cmd(action, entry, route_opts)
    proc = subprocess.run(cmd, check=False, capture_output=True, text=True)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip() or f"exit {proc.returncode}"
        raise OSError(f"{' '.join(cmd)}: {err}")


@dataclass
class RouteViewItem:
    entry: RouteEntry
    enabled: bool


def merge_routes(
    active: Sequence[RouteEntry],
    masked: Sequence[RouteEntry],
    previous: Sequence[RouteViewItem] | None = None,
) -> list[RouteViewItem]:
    """Merge kernel + mask entries, preserving *previous* row order when given."""
    active_by_order = {e.order_key(): e for e in active}
    active_keys = {e.key() for e in active}
    masked_only_by_order = {
        e.order_key(): e for e in masked if e.key() not in active_keys
    }

    if not previous:
        items = [RouteViewItem(entry=e, enabled=True) for e in active]
        for e in masked:
            if e.key() not in active_keys:
                items.append(RouteViewItem(entry=e, enabled=False))
        return items

    items: list[RouteViewItem] = []
    seen_order: set[tuple[str, str, str, str]] = set()
    for prev in previous:
        ok = prev.entry.order_key()
        if ok in active_by_order:
            items.append(RouteViewItem(entry=active_by_order[ok], enabled=True))
            seen_order.add(ok)
        elif ok in masked_only_by_order:
            items.append(RouteViewItem(entry=masked_only_by_order[ok], enabled=False))
            seen_order.add(ok)

    for e in active:
        ok = e.order_key()
        if ok not in seen_order:
            items.append(RouteViewItem(entry=e, enabled=True))
            seen_order.add(ok)
    for e in masked:
        if e.key() in active_keys:
            continue
        ok = e.order_key()
        if ok not in seen_order:
            items.append(RouteViewItem(entry=e, enabled=False))
            seen_order.add(ok)
    return items


def disable_route(
    entry: RouteEntry,
    mask_path: str | Path,
    route_opts: Sequence[str],
) -> None:
    masked = load_mask_file(mask_path)
    keys = {e.key() for e in masked}
    if entry.key() not in keys:
        masked.append(entry)
        save_mask_file(mask_path, masked)
    try:
        run_route_mod("del", entry, route_opts)
    except OSError:
        # Roll back mask append if delete failed and we just added it.
        if entry.key() not in keys:
            save_mask_file(mask_path, [e for e in masked if e.key() != entry.key()])
        raise


def enable_route(
    entry: RouteEntry,
    mask_path: str | Path,
    route_opts: Sequence[str],
) -> None:
    run_route_mod("add", entry, route_opts)
    masked = load_mask_file(mask_path)
    new_masked = [e for e in masked if e.key() != entry.key()]
    if len(new_masked) != len(masked):
        save_mask_file(mask_path, new_masked)


def toggle_route(
    item: RouteViewItem,
    mask_path: str | Path,
    route_opts: Sequence[str],
) -> None:
    if item.enabled:
        disable_route(item.entry, mask_path, route_opts)
    else:
        enable_route(item.entry, mask_path, route_opts)


def _replace_in_mask(
    mask_path: str | Path, old: RouteEntry, new: RouteEntry
) -> None:
    masked = load_mask_file(mask_path)
    out: list[RouteEntry] = []
    replaced = False
    for e in masked:
        if e.key() == old.key():
            out.append(new)
            replaced = True
        else:
            out.append(e)
    if not replaced:
        out.append(new)
    save_mask_file(mask_path, out)


def apply_route_update(
    item: RouteViewItem,
    new_entry: RouteEntry,
    mask_path: str | Path,
    route_opts: Sequence[str],
) -> RouteViewItem:
    """Replace a route's fields (metric/genmask) in kernel and/or mask file."""
    if new_entry.key() == item.entry.key():
        return item
    if item.enabled:
        run_route_mod("del", item.entry, route_opts)
        try:
            run_route_mod("add", new_entry, route_opts)
        except OSError:
            try:
                run_route_mod("add", item.entry, route_opts)
            except OSError:
                pass
            raise
        return RouteViewItem(entry=new_entry, enabled=True)
    _replace_in_mask(mask_path, item.entry, new_entry)
    return RouteViewItem(entry=new_entry, enabled=False)
