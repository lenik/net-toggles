# TODO

Future plans for `net-toggles` / `routetoggle`:

## `routetoggle`

- **IPv6 (`-6` / `-A inet6`) support**: parse and toggle IPv6 routing tables alongside IPv4.
- **`ip route` backend**: optional `iproute2` backend (`ip -j route show` / `ip route add|del`) for modern systems without `net-tools`, multiple routing tables (`table <id>`), and richer route attributes (`proto`, `scope`, `src`, `mtu`).
- **Search / filter**: `/` or `f` filter bar to narrow down large routing tables by destination, gateway, or interface.
- **Sorting**: sort rows by destination, metric, interface, or status (similar to `top`).
- **Add / edit / delete routes**: interactive prompts to create a new route, edit gateway/interface, or permanently delete a masked entry.
- **Persistence across reboot**: optional systemd unit or network hook to re-apply `/etc/route.mask` on boot.
- **Non-interactive CLI mode**: subcommands or flags (`enable`, `disable`, `list`, `status`) for scripting without the TUI.

## Other `net-toggles` utilities

- `iftoggle` / `linktoggle`: toggle network interfaces up/down with saved state.
- `dnstoggle` / `hoststoggle`: toggle entries in `/etc/hosts` or resolver configs.
