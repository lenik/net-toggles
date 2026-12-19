#!/usr/bin/env python3
# Copyright (C) 2026 Lenik <net-toggles@bodz.net>
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Route command builders and mutation helpers for routetoggle.

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Sequence

from route_core import (
    IP_BIN,
    ROUTE_BIN,
    RouteEntry,
    RouteViewItem,
    _is_host_route,
    _norm_dest,
    _norm_gw,
    genmask_to_prefix,
    load_mask_file,
    parse_ip_route_json,
    parse_route_table,
    prefix_to_genmask,
    save_mask_file,
)

def resolve_backend(backend: str, table: str = "") -> str:
    if table:
        return "ip"
    if backend in ("route", "ip"):
        return backend
    if shutil.which(ROUTE_BIN):
        return "route"
    return "ip"


def build_route_show_cmd(route_opts: Sequence[str], family: str = "inet") -> list[str]:
    cmd = [ROUTE_BIN]
    if family == "inet6" and "-6" not in route_opts and "inet6" not in route_opts:
        cmd.append("-6")
    cmd.extend(route_opts)
    return cmd


def build_ip_show_cmd(family: str = "inet", table: str = "") -> list[str]:
    cmd = [IP_BIN, "-j", "-6" if family == "inet6" else "-4", "route", "show"]
    if table:
        cmd.extend(["table", table])
    return cmd


def build_route_mod_cmd(
    action: str, entry: RouteEntry, route_opts: Sequence[str]
) -> list[str]:
    """Build `route add|del ...` for a stored entry."""
    cmd = [ROUTE_BIN]
    if entry.family == "inet6":
        cmd.extend(["-A", "inet6"])
    for opt in route_opts:
        if opt in ("-v", "--verbose"):
            cmd.append("-v")
    cmd.append(action)
    if entry.family == "inet6":
        dst = entry.destination
        if entry.genmask.startswith("/") and "/" not in dst:
            dst = f"{dst}{entry.genmask}"
        cmd.append(dst)
        gw = _norm_gw(entry.gateway, "inet6")
        if gw != "::":
            cmd.extend(["gw", gw])
        if entry.metric != "":
            cmd.extend(["metric", entry.metric])
        if entry.iface:
            cmd.extend(["dev", entry.iface])
        return cmd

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


def build_ip_mod_cmd(
    action: str, entry: RouteEntry, table: str = ""
) -> list[str]:
    """Build `ip [-4|-6] route add|del ...` for a stored entry."""
    cmd = [IP_BIN, "-6" if entry.family == "inet6" else "-4", "route", action]
    if entry.family == "inet6":
        if _norm_dest(entry.destination, "inet6") == "::" and entry.genmask in ("/0", ""):
            dst = "default"
        elif "/" in entry.destination:
            dst = entry.destination
        elif entry.genmask.startswith("/"):
            dst = f"{entry.destination}{entry.genmask}"
        else:
            dst = entry.destination
    else:
        if _norm_dest(entry.destination, "inet") == "0.0.0.0" and entry.genmask in ("0.0.0.0", "/0"):
            dst = "default"
        else:
            pfx = genmask_to_prefix(entry.genmask)
            dst = f"{entry.destination}/{pfx}" if pfx is not None else entry.destination
    cmd.append(dst)
    gw = _norm_gw(entry.gateway, entry.family)
    empty_gw = "::" if entry.family == "inet6" else "0.0.0.0"
    if gw != empty_gw:
        cmd.extend(["via", gw])
    if entry.iface:
        cmd.extend(["dev", entry.iface])
    if entry.metric != "" and entry.metric != "0":
        cmd.extend(["metric", entry.metric])
    if table:
        cmd.extend(["table", table])
    return cmd


def run_route_show(
    route_opts: Sequence[str],
    *,
    family: str = "inet",
    backend: str = "auto",
    table: str = "",
) -> tuple[list[RouteEntry], str]:
    chosen = resolve_backend(backend, table)
    cmd = (
        build_ip_show_cmd(family, table)
        if chosen == "ip"
        else build_route_show_cmd(route_opts, family)
    )
    proc = subprocess.run(cmd, check=False, capture_output=True, text=True)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip() or f"exit {proc.returncode}"
        raise OSError(f"{' '.join(cmd)}: {err}")
    text = proc.stdout
    entries = (
        parse_ip_route_json(text, family)
        if chosen == "ip"
        else parse_route_table(text)
    )
    return entries, text


def run_route_mod(
    action: str,
    entry: RouteEntry,
    route_opts: Sequence[str],
    *,
    backend: str = "auto",
    table: str = "",
) -> None:
    chosen = resolve_backend(backend, table)
    cmd = (
        build_ip_mod_cmd(action, entry, table)
        if chosen == "ip"
        else build_route_mod_cmd(action, entry, route_opts)
    )
    proc = subprocess.run(cmd, check=False, capture_output=True, text=True)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip() or f"exit {proc.returncode}"
        raise OSError(f"{' '.join(cmd)}: {err}")


def disable_route(
    entry: RouteEntry,
    mask_path: str | Path,
    route_opts: Sequence[str],
    *,
    backend: str = "auto",
    table: str = "",
) -> None:
    masked = load_mask_file(mask_path)
    keys = {e.key() for e in masked}
    if entry.key() not in keys:
        masked.append(entry)
        save_mask_file(mask_path, masked)
    try:
        run_route_mod("del", entry, route_opts, backend=backend, table=table)
    except OSError:
        if entry.key() not in keys:
            save_mask_file(mask_path, [e for e in masked if e.key() != entry.key()])
        raise


def enable_route(
    entry: RouteEntry,
    mask_path: str | Path,
    route_opts: Sequence[str],
    *,
    backend: str = "auto",
    table: str = "",
) -> None:
    run_route_mod("add", entry, route_opts, backend=backend, table=table)
    masked = load_mask_file(mask_path)
    new_masked = [e for e in masked if e.key() != entry.key()]
    if len(new_masked) != len(masked):
        save_mask_file(mask_path, new_masked)


def toggle_route(
    item: RouteViewItem,
    mask_path: str | Path,
    route_opts: Sequence[str],
    *,
    backend: str = "auto",
    table: str = "",
) -> None:
    if item.enabled:
        disable_route(item.entry, mask_path, route_opts, backend=backend, table=table)
    else:
        enable_route(item.entry, mask_path, route_opts, backend=backend, table=table)


def remove_from_mask(entry: RouteEntry, mask_path: str | Path) -> bool:
    masked = load_mask_file(mask_path)
    new_masked = [e for e in masked if e.key() != entry.key()]
    if len(new_masked) != len(masked):
        save_mask_file(mask_path, new_masked)
        return True
    return False


def delete_route(
    item: RouteViewItem,
    mask_path: str | Path,
    route_opts: Sequence[str],
    *,
    backend: str = "auto",
    table: str = "",
) -> None:
    """Permanently delete a masked entry or an active route without masking."""
    if item.enabled:
        run_route_mod("del", item.entry, route_opts, backend=backend, table=table)
    else:
        remove_from_mask(item.entry, mask_path)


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
    *,
    backend: str = "auto",
    table: str = "",
) -> RouteViewItem:
    """Replace a route's fields (metric/genmask/gw/iface) in kernel and/or mask file."""
    if new_entry.key() == item.entry.key():
        return item
    if item.enabled:
        run_route_mod("del", item.entry, route_opts, backend=backend, table=table)
        try:
            run_route_mod("add", new_entry, route_opts, backend=backend, table=table)
        except OSError:
            try:
                run_route_mod("add", item.entry, route_opts, backend=backend, table=table)
            except OSError:
                pass
            raise
        return RouteViewItem(entry=new_entry, enabled=True)
    _replace_in_mask(mask_path, item.entry, new_entry)
    return RouteViewItem(entry=new_entry, enabled=False)


def parse_add_route_spec(spec: str, family: str = "inet") -> RouteEntry:
    """Parse `<dest>[/<prefix>] [gw <gw>] [metric <m>] [dev <if>]` into RouteEntry."""
    tokens = spec.strip().split()
    if not tokens:
        raise ValueError("empty route specification")
    dst_raw = tokens[0]
    if ":" in dst_raw:
        family = "inet6"
    if family == "inet6":
        if dst_raw == "default":
            dest, genmask = "::", "/0"
        elif "/" in dst_raw:
            dest, pfx = dst_raw.split("/", 1)
            int(pfx)
            genmask = f"/{pfx}"
        else:
            dest, genmask = dst_raw, "/128"
        gw = "::"
    else:
        if dst_raw == "default":
            dest, genmask = "0.0.0.0", "0.0.0.0"
        elif "/" in dst_raw:
            dest, pfx = dst_raw.split("/", 1)
            genmask = prefix_to_genmask(int(pfx), "inet")
        else:
            dest, genmask = dst_raw, "255.255.255.255"
        gw = "0.0.0.0"

    metric = "0"
    iface = ""
    i = 1
    while i < len(tokens):
        key = tokens[i].lower()
        if key in ("gw", "via") and i + 1 < len(tokens):
            gw = tokens[i + 1]
            i += 2
        elif key == "metric" and i + 1 < len(tokens):
            metric = tokens[i + 1]
            i += 2
        elif key == "dev" and i + 1 < len(tokens):
            iface = tokens[i + 1]
            i += 2
        elif key == "netmask" and i + 1 < len(tokens):
            genmask = tokens[i + 1]
            i += 2
        else:
            raise ValueError(f"unexpected token: {tokens[i]}")

    flags = "U"
    empty_gw = "::" if family == "inet6" else "0.0.0.0"
    if gw != empty_gw:
        flags += "G"
    if (family == "inet" and genmask == "255.255.255.255") or (
        family == "inet6" and genmask == "/128"
    ):
        flags += "H"
    return RouteEntry(
        destination=dest,
        gateway=gw,
        genmask=genmask,
        flags=flags,
        metric=metric,
        iface=iface,
        family=family,
    )


def apply_mask_file(
    mask_path: str | Path,
    route_opts: Sequence[str],
    *,
    backend: str = "auto",
    table: str = "",
) -> int:
    """Delete any currently active routes that appear in *mask_path*. Returns count."""
    masked = load_mask_file(mask_path)
    if not masked:
        return 0
    families = sorted({e.family for e in masked})
    active_keys: set[tuple[str, str, str, str, str, str]] = set()
    for fam in families:
        active, _ = run_route_show(route_opts, family=fam, backend=backend, table=table)
        active_keys.update(e.key() for e in active)
    removed = 0
    for e in masked:
        if e.key() in active_keys:
            run_route_mod("del", e, route_opts, backend=backend, table=table)
            removed += 1
    return removed
