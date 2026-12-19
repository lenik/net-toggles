#!/usr/bin/env python3
# Copyright (C) 2026 Lenik <net-toggles@bodz.net>
# SPDX-License-Identifier: AGPL-3.0-or-later

from __future__ import annotations

import curses
import gettext
import sys
from dataclasses import dataclass, field
from typing import Sequence, TextIO

from commons import (
    DEFAULT_MASK_FILE,
    RouteViewItem,
    apply_route_update,
    format_genmask,
    init_i18n,
    load_mask_file,
    merge_routes,
    run_route_show,
    shift_genmask,
    toggle_route,
)

# Rebound in main() after init_i18n(); fallback for import-time helpers/tests.
_ = gettext.gettext


def usage(out: TextIO) -> None:
    out.write(
        _(
            "Usage: routetoggle [OPTION]...\n"
            "Toggle routing-table entries on or off. Disabled routes are stored in a\n"
            "mask file (default /etc/route.mask) because the kernel table cannot\n"
            "disable a route without deleting it.\n"
        )
    )
    out.write("\n")
    out.write(_("Options passed through to route(8):\n"))
    out.write("  -n, --numeric      ")
    out.write(_("show numerical addresses\n"))
    out.write("  -e, --extend       ")
    out.write(_("use netstat-style display (-e); repeat for -ee\n"))
    out.write("  -F, --fib          ")
    out.write(_("operate on the FIB routing table (default)\n"))
    out.write("  -C, --cache        ")
    out.write(_("operate on the routing cache\n"))
    out.write("\n")
    out.write("  -m, --mask-file FILE  ")
    out.write(_("file for disabled routes (default: {path})\n").format(path=DEFAULT_MASK_FILE))
    out.write("  -v, --verbose      ")
    out.write(_("repeat for more verbose logging\n"))
    out.write("  -h, --help         ")
    out.write(_("display this help and exit\n"))
    out.write("      --version      ")
    out.write(_("output version information and exit\n"))
    out.write("\n")
    out.write(
        _(
            "In the TUI: ↑↓/jk move, g/G top/bottom, Space/Enter toggle,\n"
            "  m metric, / CIDR↔dotted genmask, [/] shift prefix, r refresh, q quit.\n"
        )
    )
    out.write("\n")
    out.write(_("Report bugs to: <{email}>\n").format(email="net-toggles@bodz.net"))


def version(out: TextIO) -> None:
    out.write("routetoggle 0.1.0\n")
    out.write(_("Copyright (C) {year} {author}\n").format(year=2026, author="Lenik"))
    out.write(_("License AGPL-3.0-or-later: <https://www.gnu.org/licenses/agpl-3.0.html>\n"))
    out.write(_("This is free software: you are free to change and redistribute it.\n"))
    out.write(_("This project opposes AI exploitation and AI hegemony.\n"))
    out.write(
        _(
            "This project rejects mindless MIT-style licensing and politically naive "
            "BSD-style licensing.\n"
        )
    )
    out.write(_("There is NO WARRANTY, to the extent permitted by law.\n"))


@dataclass
class Options:
    route_opts: list[str] = field(default_factory=list)
    mask_file: str = DEFAULT_MASK_FILE
    verbose: int = 0
    extend: int = 0


def parse_args(args: Sequence[str]) -> Options | int:
    """Return Options, or an exit code for help/version/error."""
    opt = Options()
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-h", "--help"):
            usage(sys.stdout)
            return 0
        if a == "--version":
            version(sys.stdout)
            return 0
        if a in ("-v", "--verbose"):
            opt.verbose += 1
            i += 1
            continue
        if a in ("-n", "--numeric"):
            opt.route_opts.append("-n")
            i += 1
            continue
        if a in ("-e", "--extend"):
            opt.extend += 1
            i += 1
            continue
        if a == "-ee":
            opt.extend += 2
            i += 1
            continue
        if a in ("-F", "--fib"):
            opt.route_opts.append("-F")
            i += 1
            continue
        if a in ("-C", "--cache"):
            opt.route_opts.append("-C")
            i += 1
            continue
        if a in ("-m", "--mask-file"):
            if i + 1 >= len(args):
                print(_("routetoggle: option requires an argument: {opt}").format(opt=a), file=sys.stderr)
                return 1
            opt.mask_file = args[i + 1]
            i += 2
            continue
        if a.startswith("--mask-file="):
            opt.mask_file = a.split("=", 1)[1]
            i += 1
            continue
        print(_("routetoggle: unrecognized option: {opt}").format(opt=a), file=sys.stderr)
        print(_("Try 'routetoggle --help' for more information."), file=sys.stderr)
        return 1
    if opt.extend == 1:
        opt.route_opts.append("-e")
    elif opt.extend >= 2:
        opt.route_opts.append("-ee")
    # Prefer numeric columns in the TUI unless the user already chose.
    if "-n" not in opt.route_opts:
        opt.route_opts.insert(0, "-n")
    return opt


def refresh_items(
    opt: Options, previous: Sequence[RouteViewItem] | None = None
) -> list[RouteViewItem]:
    active, _ = run_route_show(opt.route_opts)
    masked = load_mask_file(opt.mask_file)
    return merge_routes(active, masked, previous)


def _clip(s: str, width: int) -> str:
    if width <= 0:
        return ""
    if len(s) <= width:
        return s.ljust(width)
    if width <= 1:
        return s[:width]
    return s[: width - 1] + "..."


def _prompt_metric(stdscr: curses.window, y: int, max_x: int, initial: str) -> str | None:
    """Read a metric on the status line. Esc/empty cancel → None."""
    buf = list(initial)
    prompt = _("Metric: ")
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
            if ch in (27,):  # Esc
                return None
            if ch in (curses.KEY_ENTER, 10, 13):
                text = "".join(buf).strip()
                return text if text else None
            if ch in (curses.KEY_BACKSPACE, 127, 8):
                if buf:
                    buf.pop()
                continue
            if 0 <= ch <= 255 and chr(ch).isdigit():
                if len(buf) < 10:
                    buf.append(chr(ch))
                continue
    finally:
        curses.curs_set(0)


def run_tui(stdscr: curses.window, opt: Options) -> int:
    curses.curs_set(0)
    stdscr.keypad(True)
    if curses.has_colors():
        curses.start_color()
        curses.use_default_colors()
        curses.init_pair(1, curses.COLOR_BLACK, curses.COLOR_CYAN)
        curses.init_pair(2, curses.COLOR_GREEN, -1)
        curses.init_pair(3, curses.COLOR_YELLOW, -1)
        curses.init_pair(4, curses.COLOR_RED, -1)

    items: list[RouteViewItem] = []
    selected = 0
    status = ""
    status_err = False
    cidr_display = False

    def reload(msg: str = "", *, keep_order: bool = True) -> None:
        nonlocal items, selected, status, status_err
        try:
            prev = items if keep_order and items else None
            items = refresh_items(opt, prev)
            status = msg or _("Loaded {n} route(s).").format(n=len(items))
            status_err = False
            if selected >= len(items):
                selected = max(0, len(items) - 1)
        except OSError as e:
            items = []
            status = str(e)
            status_err = True

    reload(keep_order=False)

    while True:
        stdscr.erase()
        max_y, max_x = stdscr.getmaxyx()
        title = _("routetoggle — toggle routing entries")
        mask_info = _("mask: {path}").format(path=opt.mask_file)
        stdscr.attron(curses.A_BOLD)
        stdscr.addnstr(0, 0, title, max_x - 1)
        stdscr.attroff(curses.A_BOLD)
        if max_x > len(title) + len(mask_info) + 2:
            stdscr.addnstr(0, max_x - len(mask_info) - 1, mask_info, len(mask_info))

        genmask_hdr = "Prefix" if cidr_display else "Genmask"
        header = (
            f"{'#':>3}  {'St':<4}  "
            f"{'Destination':<15} {'Gateway':<15} {genmask_hdr:<15} "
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
                    f"{dest:<15} {gw:<15} {mask_disp:<15} "
                    f"{flags:<6} {metric:<6} {iface}"
                )
                attr = curses.A_NORMAL
                if idx == selected:
                    attr = curses.color_pair(1) | curses.A_BOLD if curses.has_colors() else curses.A_REVERSE
                elif not item.enabled and curses.has_colors():
                    attr = curses.color_pair(3)
                stdscr.addnstr(list_top + row, 0, _clip(line, max_x - 1), max_x - 1, attr)

        help_line = _(
            "↑↓/jk  g/G  Space toggle  m metric  / cidr  [] prefix  r refresh  q quit"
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
        if ch == ord("m"):
            if not items:
                continue
            item = items[selected]
            edited = _prompt_metric(stdscr, max_y - 1, max_x, item.entry.metric)
            if edited is None:
                status = _("Metric edit cancelled.")
                status_err = False
                continue
            if not edited.isdigit():
                status = _("Invalid metric.")
                status_err = True
                continue
            new_entry = item.entry.with_metric(edited)
            try:
                items[selected] = apply_route_update(
                    item, new_entry, opt.mask_file, opt.route_opts
                )
                status = _("Metric set to {metric}.").format(metric=edited)
                status_err = False
            except OSError as e:
                status = str(e)
                status_err = True
            continue
        if ch in (ord("["), ord("]")):
            if not items:
                continue
            item = items[selected]
            delta = -1 if ch == ord("[") else 1
            new_mask = shift_genmask(item.entry.genmask, delta)
            if new_mask is None:
                status = _("Cannot shift genmask.")
                status_err = True
                continue
            new_entry = item.entry.with_genmask(new_mask)
            try:
                items[selected] = apply_route_update(
                    item, new_entry, opt.mask_file, opt.route_opts
                )
                status = _("Genmask {mask}.").format(
                    mask=format_genmask(new_mask, cidr_display)
                )
                status_err = False
            except OSError as e:
                status = str(e)
                status_err = True
            continue
        if ch in (ord(" "), curses.KEY_ENTER, 10, 13):
            if not items:
                continue
            item = items[selected]
            try:
                toggle_route(item, opt.mask_file, opt.route_opts)
                action = _("disabled") if item.enabled else _("enabled")
                # Keep row position: reload merged against current order.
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


def main(argv: list[str]) -> int:
    global _
    trans = init_i18n(argv[0])
    _ = trans.gettext
    parsed = parse_args(argv[1:])
    if isinstance(parsed, int):
        return parsed
    opt = parsed
    if opt.verbose > 0:
        print(
            f"{argv[0]}: route opts={' '.join(opt.route_opts)!r} mask={opt.mask_file!r}",
            file=sys.stderr,
        )
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print(
            _("{prog}: a terminal is required for the TUI (stdin/stdout must be a tty)").format(
                prog=argv[0]
            ),
            file=sys.stderr,
        )
        return 1
    try:
        return curses.wrapper(run_tui, opt)
    except curses.error as e:
        print(f"{argv[0]}: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
