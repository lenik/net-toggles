# TODO

Planned and completed features for `net-toggles`:

## `routetoggle`

- [x] **IPv6 (`-6` / `-A inet6`) support**: parse and toggle IPv6 routing tables alongside IPv4.
- [x] **`ip route` backend**: `-b/--backend auto|route|ip` and `-t/--table TABLE` using `ip -j route show` / `ip route add|del`.
- [x] **Search / filter**: `s` filter bar in TUI to narrow down routing tables by destination, gateway, genmask, or interface.
- [x] **Sorting**: `o`/`O` in TUI to sort rows by original order, destination, metric, interface, or status (with reverse).
- [x] **Add / edit / delete routes**: `a` to add a route, `e` to edit gateway/interface, `d`/`Del` to delete a masked or active route.
- [x] **Persistence across reboot**: `systemd/routetoggle-mask.service` running `routetoggle apply` after `network-online.target`.
- [x] **Non-interactive CLI mode**: `list`/`status`, `enable <target>`, `disable <target>`, `apply`.

## Other `net-toggles` utilities

- [x] `iftoggle`: toggle network interfaces up/down via `ip link` with saved state in `/etc/if.mask` (TUI + CLI).
- [x] `hoststoggle`: toggle entries in `/etc/hosts` in-place using `#disabled ` markers (TUI + CLI).
