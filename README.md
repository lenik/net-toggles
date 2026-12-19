# net-toggles

`net-toggles` is a small Python + Meson toolkit for network-related toggle utilities.
It currently ships **`routetoggle`**, an ncurses TUI to enable/disable routing-table
entries.

## Repository layout

- `src/` - Python sources (`routetoggle.py` and `commons.py` helpers)
- `tests/` - Python unit tests (`unittest`)
- `debian/` - Debian packaging metadata
- `po/` - gettext message catalogs
- `man/` - AsciiDoc man page sources (`man/*.adoc`)
- `meson.build` - install rules, tests, and helper targets

## `routetoggle`

Toggle individual kernel routing-table entries on or off. Because the routing
table cannot “disable” a route without deleting it, disabled entries are stored
in a mask file (default `/etc/route.mask`) and restored with `route add` when
re-enabled.

```bash
sudo routetoggle [OPTION]...
```

Options forwarded to `route`(8) / backend options:

- `-n`, `--numeric` — numerical addresses
- `-e`, `--extend` — netstat-style display (`-e`; twice → `-ee`)
- `-F`, `--fib` — FIB table (default)
- `-C`, `--cache` — routing cache
- `-4`, `-6`, `-A inet|inet6` — IPv4 or IPv6 routing table
- `-b`, `--backend auto|route|ip` — choose `route`(8) or `ip-route`(8) backend
- `-t`, `--table TABLE` — routing table name/id (uses `ip` backend)
- `-m`, `--mask-file FILE` — mask file path (default `/etc/route.mask`)

Non-interactive CLI commands: `list` / `status`, `disable TARGET`, `enable TARGET`, `apply` (also used by `systemd/routetoggle-mask.service` on boot).

TUI keys (less/top-style where practical):

- `↑`/`↓` or `j`/`k` move; `g`/`G` top/bottom; `b`/`f` page
- `Space`/`Enter` toggle (row stays in place when disabled)
- `m` edit metric; `/` toggle dotted↔CIDR genmask; `[`/`]` shift prefix
- `s` filter; `o`/`O` cycle/reverse sort; `a` add; `e` edit gw/dev; `d` delete
- `r` refresh; `q` quit

## Additional utilities

- `iftoggle [-m FILE] [list|enable IF|disable IF|apply]` — toggle network interfaces UP/DOWN via `ip link` (default mask `/etc/if.mask`).
- `hoststoggle [-f FILE] [list|enable PAT|disable PAT]` — toggle `/etc/hosts` entries in place with `#disabled ` markers.

## Build and test

### Build dependencies (Debian example)

```bash
sudo apt install meson ninja-build python3 gettext asciidoctor
```

Runtime needs `route` from **net-tools** (and usually root to change routes).

### Configure and build

Use the absolute build directory `/build`:

```bash
meson setup /build
ninja -C /build
```

### Run tests

```bash
meson test -C /build
```

Meson runs `python3 -m unittest discover` against `tests/test_*.py`.

## i18n (gettext)

`routetoggle` uses gettext translations under `po/` (`*.po` + generated `.mo` files).

NetToggles style recommends `po/LINGUAS` cover at least: **ar bn de es fr hi id it
ja ko pt ru sv ta te th tr ur vi zh_CN zh_TW** (English is the msgid source;
`zh-cn`/`zh-tw` map to `zh_CN`/`zh_TW`).

- Installed runtime loads translations from system locale dir.
- Dev runtime (`/build/routetoggle`) prefers project-local translations from `/build/po` if present.

### Sync translation catalogs

Use `posync` to update catalogs from current source strings:

```bash
ninja -C /build posync
```

`posync` will:

- add missing messages into each language from `po/LINGUAS`
- remove obsolete messages no longer used in source

### Build translation files

```bash
ninja -C /build
```

### Quick locale testing

Prefer `LANGUAGE=<lang>` for predictable gettext selection in dev shells:

```bash
LANGUAGE=ja /build/routetoggle -h
LANGUAGE=zh_CN /build/routetoggle -h
```

`LANG=<lang>.<encoding>` may depend on whether that locale is generated on your system.

## Install / symlink helpers

Normal install:

```bash
meson install -C /build
```

Debug symlink workflow (under configured prefix):

```bash
ninja -C /build install-symlinks
ninja -C /build uninstall-symlinks
```

## Debian package

```bash
dpkg-buildpackage -us -uc
```

## License

Copyright (C) 2026 Lenik <net-toggles@bodz.net>

Licensed under **AGPL-3.0-or-later**.  
This project explicitly opposes AI exploitation and AI hegemony, and rejects
mindless MIT-style licensing and politically naive BSD-style licensing.  
See `LICENSE` for the full text and supplemental project terms.
