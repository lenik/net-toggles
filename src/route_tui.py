#!/usr/bin/env python3
# Copyright (C) 2026 Lenik <net-toggles@bodz.net>
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# ncurses TUI for routetoggle.

from __future__ import annotations

import curses
import gettext
from typing import Any

from route_core import (
    SORT_KEYS,
    RouteViewItem,
    apply_route_update,
    delete_route,
    filter_items,
    format_genmask,
    load_mask_file,
    merge_routes,
    parse_add_route_spec,
    run_route_mod,
    run_route_show,
    shift_genmask,
    sort_items,
    toggle_route,
)

_ = gettext.gettext


def _refresh_items(opt: Any, previous=None) -> list[RouteViewItem]:
    active, _ = run_route_show(
        opt.route_opts, family=opt.family, backend=opt.backend, table=opt.table
    )
    masked = load_mask_file(opt.mask_file)
    return merge_routes(active, masked, previous, family=opt.family)

def _clip(s: str, width: int) -> str:
    if width <= 0:
        return ""
    if len(s) <= width:
        return s.ljust(width)
    if width <= 1:
        return s[:width]
    return s[: width - 1] + "..."


def _prompt_line(
    stdscr: curses.window,
    y: int,
    max_x: int,
    prompt: str,
    initial: str = "",
    digits_only: bool = False,
) -> str | None:
    """Read a line on the status bar. Esc cancels -> None."""
    buf = list(initial)
    curses.curs_set(1)
    try:
        while True:
            shown = prompt + "".join(buf)
            stdscr.move(y, 0)
            stdscr.clrtoeol()
            stdscr.addnstr(y, 0, _clip(shown, max_x - 1), max_x - 1)
            stdscr.move(y, min(len(shown), max_x - 2))
            stdscr.refresh()
            ch = stdscr.getch()
            if ch == 27:
                return None
            if ch in (curses.KEY_ENTER, 10, 13):
                return "".join(buf).strip()
            if ch in (curses.KEY_BACKSPACE, 127, 8):
                if buf:
                    buf.pop()
                continue
            if 32 <= ch <= 126:
                c = chr(ch)
                if digits_only and not c.isdigit():
                    continue
                if len(buf) < 120:
                    buf.append(c)
    finally:
        curses.curs_set(0)


def run_tui(stdscr: curses.window, opt: Any) -> int:
    global _
    _ = __builtins__.get('_', gettext.gettext) if isinstance(__builtins__, dict) else getattr(__builtins__, '_', gettext.gettext)
    curses.curs_set(0)
    stdscr.keypad(True)
    if curses.has_colors():
        curses.start_color()
        curses.use_default_colors()
        curses.init_pair(1, curses.COLOR_BLACK, curses.COLOR_CYAN)
        curses.init_pair(2, curses.COLOR_GREEN, -1)
        curses.init_pair(3, curses.COLOR_YELLOW, -1)
        curses.init_pair(4, curses.COLOR_RED, -1)

    all_items: list[RouteViewItem] = []
    selected = 0
    status = ""
    status_err = False
    cidr_display = opt.family == "inet6"
    filter_text = ""
    sort_idx = 0
    sort_rev = False

    def visible_items() -> list[RouteViewItem]:
        filtered = filter_items(all_items, filter_text)
        return sort_items(filtered, SORT_KEYS[sort_idx], reverse=sort_rev)

    def reload(msg: str = "", *, keep_order: bool = True) -> None:
        nonlocal all_items, selected, status, status_err
        try:
            prev = all_items if keep_order and all_items else None
            all_items = _refresh_items(opt, prev)
            status = msg or _("Loaded {n} route(s).").format(n=len(all_items))
            status_err = False
            vis = visible_items()
            if selected >= len(vis):
                selected = max(0, len(vis) - 1)
        except OSError as e:
            all_items = []
            status = str(e)
            status_err = True

    reload(keep_order=False)

    while True:
        items = visible_items()
        if selected >= len(items):
            selected = max(0, len(items) - 1)

        stdscr.erase()
        max_y, max_x = stdscr.getmaxyx()
        fam_tag = "IPv6" if opt.family == "inet6" else "IPv4"
        sort_tag = SORT_KEYS[sort_idx] + ("↓" if sort_rev else "")
        title = _("routetoggle ({fam}) — sort:{sort}").format(fam=fam_tag, sort=sort_tag)
        if filter_text:
            title += f"  filter:{filter_text}"
        mask_info = _("mask: {path}").format(path=opt.mask_file)
        stdscr.attron(curses.A_BOLD)
        stdscr.addnstr(0, 0, title, max_x - 1)
        stdscr.attroff(curses.A_BOLD)
        if max_x > len(title) + len(mask_info) + 2:
            stdscr.addnstr(0, max_x - len(mask_info) - 1, mask_info, len(mask_info))

        genmask_hdr = "Prefix" if cidr_display else "Genmask"
        header = (
            f"{'#':>3}  {'St':<4}  "
            f"{'Destination':<18} {'Gateway':<18} {genmask_hdr:<15} "
            f"{'Flags':<6} {'Metric':<6} {'Iface'}"
        )
        stdscr.attron(curses.A_UNDERLINE)
        stdscr.addnstr(1, 0, _clip(header, max_x - 1), max_x - 1)
        stdscr.attroff(curses.A_UNDERLINE)

        list_top = 2
        list_bottom = max_y - 3
        list_h = max(1, list_bottom - list_top + 1)
        if not items:
            stdscr.addnstr(list_top, 0, _("(no routes)"), max_x - 1)
        else:
            page_start = max(0, selected - list_h + 1) if selected >= list_h else 0
            page_start = min(page_start, max(0, len(items) - list_h))
            for row, idx in enumerate(range(page_start, min(len(items), page_start + list_h))):
                item = items[idx]
                dest, gw, mask, flags, metric, iface = item.entry.display_row()
                mask_disp = format_genmask(mask, cidr_display)
                st = "[*]" if item.enabled else "[ ]"
                line = (
                    f"{idx + 1:3d}  {st:<4}  "
                    f"{dest:<18} {gw:<18} {mask_disp:<15} "
                    f"{flags:<6} {metric:<6} {iface}"
                )
                attr = curses.A_NORMAL
                if idx == selected:
                    attr = curses.color_pair(1) | curses.A_BOLD if curses.has_colors() else curses.A_REVERSE
                elif not item.enabled and curses.has_colors():
                    attr = curses.color_pair(3)
                stdscr.addnstr(list_top + row, 0, _clip(line, max_x - 1), max_x - 1, attr)

        help_line = _(
            "↑↓/jk Space toggle  m metric  / cidr  [] pfx  s filter  o/O sort  a add  e edit  d del  r ref  q quit"
        )
        stdscr.addnstr(max_y - 2, 0, _clip(help_line, max_x - 1), max_x - 1, curses.A_DIM)

        st_attr = curses.A_NORMAL
        if status_err and curses.has_colors():
            st_attr = curses.color_pair(4)
        stdscr.addnstr(max_y - 1, 0, _clip(status, max_x - 1), max_x - 1, st_attr)
        stdscr.refresh()

        ch = stdscr.getch()
        if ch in (ord("q"), ord("Q"), 27):
            return 0
        if ch in (curses.KEY_UP, ord("k")):
            if items:
                selected = (selected - 1) % len(items)
            continue
        if ch in (curses.KEY_DOWN, ord("j")):
            if items:
                selected = (selected + 1) % len(items)
            continue
        if ch == ord("g"):
            selected = 0
            continue
        if ch == ord("G"):
            if items:
                selected = len(items) - 1
            continue
        if ch in (curses.KEY_PPAGE, ord("b")):
            if items:
                selected = max(0, selected - list_h)
            continue
        if ch in (curses.KEY_NPAGE, ord("f")):
            if items:
                selected = min(len(items) - 1, selected + list_h)
            continue
        if ch in (ord("r"), ord("R"), curses.KEY_RESIZE):
            reload(_("Refreshed."), keep_order=ch == curses.KEY_RESIZE)
            continue
        if ch == ord("/"):
            cidr_display = not cidr_display
            status = (
                _("Genmask display: CIDR (/24).")
                if cidr_display
                else _("Genmask display: dotted (255.255.255.0).")
            )
            status_err = False
            continue
        if ch == ord("s"):
            entered = _prompt_line(stdscr, max_y - 1, max_x, _("Filter: "), filter_text)
            if entered is not None:
                filter_text = entered
                selected = 0
                status = (
                    _("Filter: {q}").format(q=filter_text)
                    if filter_text
                    else _("Filter cleared.")
                )
                status_err = False
            continue
        if ch == ord("o"):
            sort_idx = (sort_idx + 1) % len(SORT_KEYS)
            status = _("Sort by {key}.").format(key=SORT_KEYS[sort_idx])
            status_err = False
            continue
        if ch == ord("O"):
            sort_rev = not sort_rev
            status = _("Sort order reversed.")
            status_err = False
            continue
        if ch == ord("a"):
            spec = _prompt_line(
                stdscr, max_y - 1, max_x, _("Add route (dest[/pfx] [gw G] [metric M] [dev I]): ")
            )
            if not spec:
                status = _("Add route cancelled.")
                status_err = False
                continue
            try:
                entry = parse_add_route_spec(spec, family=opt.family)
                run_route_mod(
                    "add", entry, opt.route_opts, backend=opt.backend, table=opt.table
                )
                reload(_("Added route {dest}.").format(dest=entry.destination), keep_order=True)
            except (ValueError, OSError) as e:
                status = str(e)
                status_err = True
            continue
        if ch == ord("e"):
            if not items:
                continue
            item = items[selected]
            initial = f"{item.entry.gateway} {item.entry.iface}".strip()
            entered = _prompt_line(stdscr, max_y - 1, max_x, _("Gateway Iface: "), initial)
            if entered is None:
                status = _("Edit cancelled.")
                status_err = False
                continue
            parts = entered.split()
            if not parts:
                status = _("Edit cancelled.")
                status_err = False
                continue
            new_gw = parts[0]
            new_if = parts[1] if len(parts) > 1 else item.entry.iface
            new_entry = item.entry.with_gateway_iface(new_gw, new_if)
            try:
                apply_route_update(
                    item,
                    new_entry,
                    opt.mask_file,
                    opt.route_opts,
                    backend=opt.backend,
                    table=opt.table,
                )
                reload(_("Updated route {dest}.").format(dest=new_entry.destination), keep_order=True)
            except OSError as e:
                status = str(e)
                status_err = True
            continue
        if ch in (ord("d"), curses.KEY_DC):
            if not items:
                continue
            item = items[selected]
            if item.enabled:
                ans = _prompt_line(
                    stdscr,
                    max_y - 1,
                    max_x,
                    _("Delete active route {dest} without masking? [y/N]: ").format(
                        dest=item.entry.destination
                    ),
                )
                if not ans or ans.lower() != "y":
                    status = _("Delete cancelled.")
                    status_err = False
                    continue
            try:
                delete_route(
                    item,
                    opt.mask_file,
                    opt.route_opts,
                    backend=opt.backend,
                    table=opt.table,
                )
                reload(_("Deleted route {dest}.").format(dest=item.entry.destination), keep_order=True)
            except OSError as e:
                status = str(e)
                status_err = True
            continue
        if ch == ord("m"):
            if not items:
                continue
            item = items[selected]
            edited = _prompt_line(
                stdscr, max_y - 1, max_x, _("Metric: "), item.entry.metric, digits_only=True
            )
            if not edited:
                status = _("Metric edit cancelled.")
                status_err = False
                continue
            new_entry = item.entry.with_metric(edited)
            try:
                apply_route_update(
                    item,
                    new_entry,
                    opt.mask_file,
                    opt.route_opts,
                    backend=opt.backend,
                    table=opt.table,
                )
                reload(_("Metric set to {metric}.").format(metric=edited), keep_order=True)
            except OSError as e:
                status = str(e)
                status_err = True
            continue
        if ch in (ord("["), ord("]")):
            if not items:
                continue
            item = items[selected]
            delta = -1 if ch == ord("[") else 1
            new_mask = shift_genmask(item.entry.genmask, delta, family=item.entry.family)
            if new_mask is None:
                status = _("Cannot shift genmask.")
                status_err = True
                continue
            new_entry = item.entry.with_genmask(new_mask)
            try:
                apply_route_update(
                    item,
                    new_entry,
                    opt.mask_file,
                    opt.route_opts,
                    backend=opt.backend,
                    table=opt.table,
                )
                reload(
                    _("Genmask {mask}.").format(
                        mask=format_genmask(new_mask, cidr_display)
                    ),
                    keep_order=True,
                )
            except OSError as e:
                status = str(e)
                status_err = True
            continue
        if ch in (ord(" "), curses.KEY_ENTER, 10, 13):
            if not items:
                continue
            item = items[selected]
            try:
                toggle_route(
                    item,
                    opt.mask_file,
                    opt.route_opts,
                    backend=opt.backend,
                    table=opt.table,
                )
                action = _("disabled") if item.enabled else _("enabled")
                reload(
                    _("Route {dest} {action}.").format(
                        dest=item.entry.destination, action=action
                    ),
                    keep_order=True,
                )
            except OSError as e:
                status = str(e)
                status_err = True
            continue

