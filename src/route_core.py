#!/usr/bin/env python3
# Copyright (C) 2026 Lenik <net-toggles@bodz.net>
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Shared helpers for routetoggle: i18n, route(8) & ip-route(8) parsing,
# IPv4/IPv6 support, mask-file I/O, filtering, and sorting.

from __future__ import annotations

import gettext
import json
import locale
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Iterable, Sequence

TEXT_DOMAIN = "net-toggles"
DEFAULT_MASK_FILE = "/etc/route.mask"
ROUTE_BIN = os.environ.get("ROUTETOGGLE_ROUTE", "route")
IP_BIN = os.environ.get("ROUTETOGGLE_IP", "ip")

_HEADER_V4_RE = re.compile(r"^Destination\s+Gateway\s+Genmask\b", re.I)
_HEADER_V6_RE = re.compile(r"^Destination\s+Next\s+Hop\s+Flag\b", re.I)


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
    family: str = "inet"
    ref: str = "0"
    use: str = "0"
    mss: str = ""
    window: str = ""
    irtt: str = ""
    protocol: str = ""
    scope: str = ""
    prefsrc: str = ""
    mtu: str = ""
    extras: dict[str, str] = field(default_factory=dict)

    def key(self) -> tuple[str, str, str, str, str, str]:
        return (
            self.family,
            _norm_dest(self.destination, self.family),
            _norm_gw(self.gateway, self.family),
            self.genmask,
            self.metric,
            self.iface,
        )

    def order_key(self) -> tuple[str, str, str, str, str]:
        """Identity used to keep list position across enable/disable."""
        return (
            self.family,
            _norm_dest(self.destination, self.family),
            _norm_gw(self.gateway, self.family),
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

    def with_gateway_iface(self, gateway: str, iface: str) -> RouteEntry:
        return replace(self, gateway=gateway, iface=iface)

    def to_mask_line(self) -> str:
        cols = [
            self.destination,
            self.gateway,
            self.genmask,
            self.flags,
            self.metric,
            self.iface,
        ]
        if self.family != "inet":
            cols.append(self.family)
        return "\t".join(cols)

    @classmethod
    def from_mask_fields(cls, fields: Sequence[str]) -> RouteEntry:
        if len(fields) < 6:
            raise ValueError(f"mask line needs at least 6 fields, got {len(fields)}")
        family = fields[6] if len(fields) >= 7 else ("inet6" if ":" in fields[0] else "inet")
        return cls(
            destination=fields[0],
            gateway=fields[1],
            genmask=fields[2],
            flags=fields[3],
            metric=fields[4],
            iface=fields[5],
            family=family,
        )


def _norm_dest(dest: str, family: str = "inet") -> str:
    if family == "inet6":
        if dest in ("default", "::", "::/0"):
            return "::"
        return dest
    if dest in ("default", "0.0.0.0", "0"):
        return "0.0.0.0"
    return dest


def _norm_gw(gw: str, family: str = "inet") -> str:
    if family == "inet6":
        if gw in ("*", "-", "", "::", "0.0.0.0"):
            return "::"
        return gw
    if gw in ("*", "-", ""):
        return "0.0.0.0"
    return gw


def _is_host_route(entry: RouteEntry) -> bool:
    if entry.family == "inet6":
        return entry.genmask == "/128" or "H" in entry.flags
    return "H" in entry.flags or entry.genmask == "255.255.255.255"


def genmask_to_prefix(genmask: str) -> int | None:
    """Convert dotted IPv4 netmask or '/N' to prefix length, or None if invalid."""
    if genmask.startswith("/"):
        try:
            n = int(genmask[1:])
            return n if 0 <= n <= 128 else None
        except ValueError:
            return None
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


def prefix_to_genmask(prefix: int, family: str = "inet") -> str:
    if family == "inet6":
        if prefix < 0 or prefix > 128:
            raise ValueError(f"IPv6 prefix out of range: {prefix}")
        return f"/{prefix}"
    if prefix < 0 or prefix > 32:
        raise ValueError(f"prefix out of range: {prefix}")
    mask = (0xFFFFFFFF << (32 - prefix)) & 0xFFFFFFFF if prefix else 0
    return ".".join(str((mask >> shift) & 0xFF) for shift in (24, 16, 8, 0))


def format_genmask(genmask: str, cidr: bool) -> str:
    if genmask.startswith("/"):
        return genmask
    if not cidr:
        return genmask
    prefix = genmask_to_prefix(genmask)
    if prefix is None:
        return genmask
    return f"/{prefix}"


def shift_genmask(genmask: str, delta: int, family: str = "inet") -> str | None:
    """Shift prefix length by delta ([ = -1, ] = +1). None if not possible."""
    prefix = genmask_to_prefix(genmask)
    if prefix is None:
        return None
    max_bits = 128 if (family == "inet6" or genmask.startswith("/")) else 32
    new_prefix = prefix + delta
    if new_prefix < 0 or new_prefix > max_bits:
        return None
    return prefix_to_genmask(new_prefix, "inet6" if max_bits == 128 else "inet")


def parse_route_table_v6(text: str) -> list[RouteEntry]:
    """Parse `route -6 -n` output."""
    lines = text.splitlines()
    header_idx = -1
    for i, line in enumerate(lines):
        if _HEADER_V6_RE.match(line.strip()):
            header_idx = i
            break
    if header_idx < 0:
        return []
    entries: list[RouteEntry] = []
    for line in lines[header_idx + 1 :]:
        raw = line.strip()
        if not raw or raw.startswith("Kernel "):
            continue
        parts = raw.split()
        if len(parts) < 7:
            continue
        dst_raw, next_hop, flags, metric, ref, use, iface = parts[:7]
        if "/" in dst_raw:
            dest, pfx = dst_raw.split("/", 1)
            genmask = f"/{pfx}"
        else:
            dest = dst_raw
            genmask = "/128"
        entries.append(
            RouteEntry(
                destination=dest,
                gateway=next_hop,
                genmask=genmask,
                flags=flags,
                metric=metric,
                iface=iface,
                family="inet6",
                ref=ref,
                use=use,
            )
        )
    return entries


def parse_route_table(text: str) -> list[RouteEntry]:
    """Parse `route` display output (IPv4 or IPv6) into entries."""
    lines = text.splitlines()
    for line in lines:
        if _HEADER_V6_RE.match(line.strip()):
            return parse_route_table_v6(text)
    header_idx = -1
    columns: list[str] = []
    for i, line in enumerate(lines):
        if _HEADER_V4_RE.match(line.strip()):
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
        if len(parts) > len(columns):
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
                family="inet",
                ref=get("ref", "0"),
                use=get("use", "0"),
                mss=get("mss"),
                window=get("window"),
                irtt=get("irtt"),
            )
        )
    return entries


def parse_ip_route_json(text: str, family: str = "inet") -> list[RouteEntry]:
    """Parse `ip -j [-4|-6] route show` JSON output into RouteEntry list."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return []
    if not isinstance(data, list):
        return []
    entries: list[RouteEntry] = []
    for obj in data:
        if not isinstance(obj, dict):
            continue
        dst_raw = str(obj.get("dst", ""))
        if not dst_raw:
            continue
        if family == "inet6":
            if dst_raw == "default":
                dest, genmask = "::", "/0"
            elif "/" in dst_raw:
                dest, pfx = dst_raw.split("/", 1)
                genmask = f"/{pfx}"
            else:
                dest, genmask = dst_raw, "/128"
            gw = str(obj.get("gateway", "::"))
        else:
            if dst_raw == "default":
                dest, genmask = "0.0.0.0", "0.0.0.0"
            elif "/" in dst_raw:
                dest, pfx = dst_raw.split("/", 1)
                try:
                    genmask = prefix_to_genmask(int(pfx), "inet")
                except ValueError:
                    genmask = f"/{pfx}"
            else:
                dest, genmask = dst_raw, "255.255.255.255"
            gw = str(obj.get("gateway", "0.0.0.0"))

        flags = "U"
        if obj.get("gateway"):
            flags += "G"
        if (family == "inet" and genmask == "255.255.255.255") or (
            family == "inet6" and genmask == "/128"
        ):
            flags += "H"
        if obj.get("type") in ("blackhole", "unreachable", "prohibit"):
            flags += "!"

        metric = str(obj.get("metric", 0))
        iface = str(obj.get("dev", ""))
        entries.append(
            RouteEntry(
                destination=dest,
                gateway=gw,
                genmask=genmask,
                flags=flags,
                metric=metric,
                iface=iface,
                family=family,
                protocol=str(obj.get("protocol", "")),
                scope=str(obj.get("scope", "")),
                prefsrc=str(obj.get("prefsrc", "")),
                mtu=str(obj.get("mtu", "")),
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
        "# Destination Gateway Genmask Flags Metric Iface [Family]",
    ]
    for e in entries:
        lines.append(e.to_mask_line())
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    tmp.replace(p)


@dataclass
class RouteViewItem:
    entry: RouteEntry
    enabled: bool


def merge_routes(
    active: Sequence[RouteEntry],
    masked: Sequence[RouteEntry],
    previous: Sequence[RouteViewItem] | None = None,
    *,
    family: str | None = None,
) -> list[RouteViewItem]:
    """Merge kernel + mask entries, preserving *previous* row order when given."""
    if family:
        masked = [e for e in masked if e.family == family]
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
    seen_order: set[tuple[str, str, str, str, str]] = set()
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


def filter_items(items: Sequence[RouteViewItem], query: str) -> list[RouteViewItem]:
    q = query.strip().lower()
    if not q:
        return list(items)
    out: list[RouteViewItem] = []
    for item in items:
        e = item.entry
        hay = " ".join(
            [e.destination, e.gateway, e.genmask, format_genmask(e.genmask, True), e.flags, e.metric, e.iface]
        ).lower()
        if q in hay:
            out.append(item)
    return out


SORT_KEYS = ("order", "destination", "metric", "iface", "status")


def sort_items(
    items: Sequence[RouteViewItem], sort_by: str, reverse: bool = False
) -> list[RouteViewItem]:
    if sort_by == "order":
        return list(reversed(items)) if reverse else list(items)

    def key_fn(item: RouteViewItem):
        e = item.entry
        if sort_by == "destination":
            return (e.destination, e.genmask, e.iface)
        if sort_by == "metric":
            try:
                m = int(e.metric)
            except ValueError:
                m = 0
            return (m, e.destination, e.iface)
        if sort_by == "iface":
            return (e.iface, e.destination)
        if sort_by == "status":
            return (0 if item.enabled else 1, e.destination)
        return (e.destination,)

    return sorted(items, key=key_fn, reverse=reverse)



# Re-export runtime/mutation helpers from route_ops for backwards compatibility.
from route_ops import (  # noqa: E402, F401
    apply_mask_file,
    apply_route_update,
    build_ip_mod_cmd,
    build_ip_show_cmd,
    build_route_mod_cmd,
    build_route_show_cmd,
    delete_route,
    disable_route,
    enable_route,
    parse_add_route_spec,
    remove_from_mask,
    resolve_backend,
    run_route_mod,
    run_route_show,
    toggle_route,
)
