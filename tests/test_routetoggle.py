from __future__ import annotations

import importlib.machinery
import importlib.util
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from route_core import (
    RouteEntry,
    RouteViewItem,
    apply_mask_file,
    apply_route_update,
    build_ip_mod_cmd,
    build_route_mod_cmd,
    delete_route,
    disable_route,
    enable_route,
    filter_items,
    format_genmask,
    genmask_to_prefix,
    load_mask_file,
    merge_routes,
    parse_add_route_spec,
    parse_ip_route_json,
    parse_route_table,
    prefix_to_genmask,
    save_mask_file,
    shift_genmask,
    sort_items,
)

SAMPLE_ROUTE_N = """\
Kernel IP routing table
Destination     Gateway         Genmask         Flags Metric Ref    Use Iface
0.0.0.0         172.20.10.1     0.0.0.0         UG    50     0        0 wlp0s20f3
172.17.0.0      0.0.0.0         255.255.0.0     U     0      0        0 docker0
172.27.255.132  0.0.0.0         255.255.255.255 UH    0      0        0 awg27-tun102
"""

SAMPLE_ROUTE_E = """\
Kernel IP routing table
Destination     Gateway         Genmask         Flags   MSS Window  irtt Iface
0.0.0.0         172.20.10.1     0.0.0.0         UG        0 0          0 eth0
"""

SAMPLE_ROUTE_V6 = """\
Kernel IPv6 routing table
Destination                    Next Hop                   Flag Met Ref  Use If
fe80::/64                      ::                         U    256 1      0 eth0
::/0                           fe80::1                    UG   100 0      0 eth0
"""

SAMPLE_IP_JSON_V4 = """\
[
  {"dst": "default", "gateway": "192.168.1.1", "dev": "eth0", "protocol": "dhcp", "metric": 100},
  {"dst": "10.0.0.0/24", "dev": "eth0", "protocol": "kernel", "scope": "link", "prefsrc": "10.0.0.2"}
]
"""

SAMPLE_IP_JSON_V6 = """\
[
  {"dst": "default", "gateway": "fe80::1", "dev": "eth0", "metric": 100},
  {"dst": "2001:db8::/32", "dev": "eth0", "metric": 256}
]
"""

SAMPLE_IP_LINK_JSON = """\
[
  {"ifindex": 1, "ifname": "lo", "flags": ["LOOPBACK", "UP"], "mtu": 65536, "operstate": "UNKNOWN", "address": "00:00:00:00:00:00"},
  {"ifindex": 2, "ifname": "eth0", "flags": ["BROADCAST", "UP"], "mtu": 1500, "operstate": "UP", "address": "aa:bb:cc:dd:ee:ff"},
  {"ifindex": 3, "ifname": "eth1", "flags": ["BROADCAST"], "mtu": 1500, "operstate": "DOWN", "address": "11:22:33:44:55:66"}
]
"""


def _load_script(name: str):
    if name in sys.modules:
        return sys.modules[name]
    src = Path(__file__).resolve().parent.parent / "src" / f"{name}.py.in"
    loader = importlib.machinery.SourceFileLoader(name, str(src))
    spec = importlib.util.spec_from_loader(name, loader)
    assert spec is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    loader.exec_module(mod)
    return mod


class ParseRouteTests(unittest.TestCase):
    def test_parse_route_n(self) -> None:
        entries = parse_route_table(SAMPLE_ROUTE_N)
        self.assertEqual(len(entries), 3)
        self.assertEqual(entries[0].destination, "0.0.0.0")
        self.assertEqual(entries[0].gateway, "172.20.10.1")
        self.assertEqual(entries[0].iface, "wlp0s20f3")
        self.assertEqual(entries[0].metric, "50")
        self.assertEqual(entries[2].flags, "UH")
        self.assertEqual(entries[2].genmask, "255.255.255.255")

    def test_parse_route_e(self) -> None:
        entries = parse_route_table(SAMPLE_ROUTE_E)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].iface, "eth0")
        self.assertEqual(entries[0].mss, "0")

    def test_parse_route_v6(self) -> None:
        entries = parse_route_table(SAMPLE_ROUTE_V6)
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0].family, "inet6")
        self.assertEqual(entries[0].destination, "fe80::")
        self.assertEqual(entries[0].genmask, "/64")
        self.assertEqual(entries[1].gateway, "fe80::1")

    def test_parse_ip_json(self) -> None:
        v4 = parse_ip_route_json(SAMPLE_IP_JSON_V4, "inet")
        self.assertEqual(len(v4), 2)
        self.assertEqual(v4[0].destination, "0.0.0.0")
        self.assertEqual(v4[0].gateway, "192.168.1.1")
        self.assertEqual(v4[1].genmask, "255.255.255.0")
        self.assertEqual(v4[1].prefsrc, "10.0.0.2")

        v6 = parse_ip_route_json(SAMPLE_IP_JSON_V6, "inet6")
        self.assertEqual(len(v6), 2)
        self.assertEqual(v6[0].destination, "::")
        self.assertEqual(v6[1].genmask, "/32")

    def test_parse_empty(self) -> None:
        self.assertEqual(parse_route_table("no header\n"), [])


class MaskFileTests(unittest.TestCase):
    def test_roundtrip_v4_and_v6(self) -> None:
        entries = parse_route_table(SAMPLE_ROUTE_N)[:1] + parse_route_table(SAMPLE_ROUTE_V6)[:1]
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "route.mask"
            save_mask_file(path, entries)
            loaded = load_mask_file(path)
            self.assertEqual([e.key() for e in loaded], [e.key() for e in entries])
            self.assertEqual(loaded[1].family, "inet6")

    def test_missing_file(self) -> None:
        self.assertEqual(load_mask_file("/nonexistent/route.mask"), [])


class MergeFilterSortCmdTests(unittest.TestCase):
    def test_merge_active_and_masked(self) -> None:
        active = parse_route_table(SAMPLE_ROUTE_N)[:1]
        masked = [
            RouteEntry(
                destination="10.0.0.0",
                gateway="192.168.1.1",
                genmask="255.0.0.0",
                flags="UG",
                metric="0",
                iface="eth0",
            )
        ]
        items = merge_routes(active, masked)
        self.assertEqual(len(items), 2)
        self.assertTrue(items[0].enabled)
        self.assertFalse(items[1].enabled)

    def test_merge_skips_masked_still_active(self) -> None:
        active = parse_route_table(SAMPLE_ROUTE_N)[:1]
        items = merge_routes(active, active)
        self.assertEqual(len(items), 1)
        self.assertTrue(items[0].enabled)

    def test_merge_preserves_order_after_disable(self) -> None:
        active = parse_route_table(SAMPLE_ROUTE_N)
        previous = [RouteViewItem(e, True) for e in active]
        still_active = [active[0], active[2]]
        masked = [active[1]]
        items = merge_routes(still_active, masked, previous)
        self.assertEqual([i.entry.order_key() for i in items], [e.order_key() for e in active])
        self.assertTrue(items[0].enabled)
        self.assertFalse(items[1].enabled)
        self.assertTrue(items[2].enabled)

    def test_filter_and_sort(self) -> None:
        items = [RouteViewItem(e, True) for e in parse_route_table(SAMPLE_ROUTE_N)]
        self.assertEqual(len(filter_items(items, "docker0")), 1)
        self.assertEqual(len(filter_items(items, "/16")), 1)
        by_metric = sort_items(items, "metric", reverse=True)
        self.assertEqual(by_metric[0].entry.metric, "50")

    def test_build_cmds(self) -> None:
        e = parse_route_table(SAMPLE_ROUTE_N)[0]
        cmd = build_route_mod_cmd("del", e, [])
        self.assertEqual(cmd[0:3], ["route", "del", "-net"])
        self.assertIn("default", cmd)
        self.assertIn("gw", cmd)

        ip_cmd = build_ip_mod_cmd("add", e, table="100")
        self.assertEqual(ip_cmd[:4], ["ip", "-4", "route", "add"])
        self.assertIn("default", ip_cmd)
        self.assertIn("via", ip_cmd)
        self.assertIn("table", ip_cmd)
        self.assertIn("100", ip_cmd)

        e6 = parse_route_table(SAMPLE_ROUTE_V6)[1]
        cmd6 = build_route_mod_cmd("del", e6, [])
        self.assertIn("-A", cmd6)
        self.assertIn("inet6", cmd6)

    def test_parse_add_route_spec(self) -> None:
        e = parse_add_route_spec("10.1.0.0/16 gw 192.168.1.1 metric 20 dev eth0")
        self.assertEqual(e.destination, "10.1.0.0")
        self.assertEqual(e.genmask, "255.255.0.0")
        self.assertEqual(e.gateway, "192.168.1.1")
        self.assertEqual(e.metric, "20")
        self.assertEqual(e.iface, "eth0")


class ToggleTests(unittest.TestCase):
    def test_disable_saves_mask_and_deletes(self) -> None:
        entry = parse_route_table(SAMPLE_ROUTE_N)[0]
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "route.mask"
            with mock.patch("route_ops.run_route_mod") as mod:
                disable_route(entry, path, ["-n"])
                mod.assert_called_once()
            loaded = load_mask_file(path)
            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0].key(), entry.key())

    def test_disable_rolls_back_mask_on_failure(self) -> None:
        entry = parse_route_table(SAMPLE_ROUTE_N)[0]
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "route.mask"
            with mock.patch(
                "route_ops.run_route_mod", side_effect=OSError("permission denied")
            ):
                with self.assertRaises(OSError):
                    disable_route(entry, path, [])
            self.assertEqual(load_mask_file(path), [])

    def test_enable_adds_and_removes_mask(self) -> None:
        entry = parse_route_table(SAMPLE_ROUTE_N)[0]
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "route.mask"
            save_mask_file(path, [entry])
            with mock.patch("route_ops.run_route_mod") as mod:
                enable_route(entry, path, [])
                mod.assert_called_once()
            self.assertEqual(load_mask_file(path), [])

    def test_delete_masked_entry(self) -> None:
        entry = parse_route_table(SAMPLE_ROUTE_N)[1]
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "route.mask"
            save_mask_file(path, [entry])
            delete_route(RouteViewItem(entry, False), path, [])
            self.assertEqual(load_mask_file(path), [])

    def test_apply_mask_file(self) -> None:
        active = parse_route_table(SAMPLE_ROUTE_N)
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "route.mask"
            save_mask_file(path, [active[1]])
            with mock.patch("route_ops.run_route_show", return_value=(active, "")), \
                 mock.patch("route_ops.run_route_mod") as mod:
                n = apply_mask_file(path, ["-n"])
                self.assertEqual(n, 1)
                mod.assert_called_once()


class GenmaskTests(unittest.TestCase):
    def test_prefix_roundtrip(self) -> None:
        self.assertEqual(genmask_to_prefix("255.255.255.0"), 24)
        self.assertEqual(prefix_to_genmask(24), "255.255.255.0")
        self.assertEqual(prefix_to_genmask(0), "0.0.0.0")
        self.assertEqual(prefix_to_genmask(32), "255.255.255.255")

    def test_format_and_shift(self) -> None:
        self.assertEqual(format_genmask("255.255.255.0", True), "/24")
        self.assertEqual(format_genmask("255.255.255.0", False), "255.255.255.0")
        self.assertEqual(shift_genmask("255.255.255.0", -1), "255.255.254.0")
        self.assertEqual(shift_genmask("255.255.255.0", 1), "255.255.255.128")
        self.assertEqual(shift_genmask("/64", -1, "inet6"), "/63")
        self.assertEqual(shift_genmask("/64", 1, "inet6"), "/65")
        self.assertIsNone(shift_genmask("255.255.255.255", 1))
        self.assertIsNone(shift_genmask("0.0.0.0", -1))

    def test_apply_update_disabled(self) -> None:
        entry = parse_route_table(SAMPLE_ROUTE_N)[1]
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "route.mask"
            save_mask_file(path, [entry])
            item = RouteViewItem(entry, False)
            new = entry.with_metric("9")
            out = apply_route_update(item, new, path, [])
            self.assertFalse(out.enabled)
            self.assertEqual(out.entry.metric, "9")
            loaded = load_mask_file(path)
            self.assertEqual(loaded[0].metric, "9")


class CliAndToolsTests(unittest.TestCase):
    def test_routetoggle_parse_options(self) -> None:
        rt = _load_script("routetoggle")
        opt = rt.parse_args(["-n", "-e", "--extend", "-6", "-b", "ip", "-t", "main", "-m", "/tmp/x.mask", "list"])
        assert not isinstance(opt, int)
        self.assertIn("-n", opt.route_opts)
        self.assertIn("-ee", opt.route_opts)
        self.assertEqual(opt.family, "inet6")
        self.assertEqual(opt.backend, "ip")
        self.assertEqual(opt.table, "main")
        self.assertEqual(opt.mask_file, "/tmp/x.mask")
        self.assertEqual(opt.command, ["list"])

    def test_routetoggle_help_returns_zero(self) -> None:
        rt = _load_script("routetoggle")
        buf = io.StringIO()
        with mock.patch.object(rt.sys, "stdout", buf):
            self.assertEqual(rt.parse_args(["--help"]), 0)
        self.assertIn("Usage: routetoggle", buf.getvalue())

    def test_iftoggle_parse_and_toggle(self) -> None:
        it = _load_script("iftoggle")
        links = it.parse_ip_link_json(SAMPLE_IP_LINK_JSON)
        self.assertEqual(len(links), 3)
        self.assertTrue(links[1].up)
        self.assertFalse(links[2].up)
        with tempfile.TemporaryDirectory() as td:
            mask = Path(td) / "if.mask"
            with mock.patch.object(it, "set_link_state") as setter:
                self.assertFalse(it.toggle_link(links[1], mask))
                setter.assert_called_once_with("eth0", False)
            self.assertEqual(it.load_if_mask(mask), ["eth0"])

    def test_hoststoggle_parse_and_toggle(self) -> None:
        ht = _load_script("hoststoggle")
        with tempfile.TemporaryDirectory() as td:
            hf = Path(td) / "hosts"
            hf.write_text("# comment\n127.0.0.1 localhost\n10.0.0.5 app.local\n", encoding="utf-8")
            items = ht.load_hosts(hf)
            self.assertEqual(len(items), 2)
            self.assertTrue(items[1].enabled)
            self.assertFalse(ht.toggle_hosts_line(hf, items[1].line_no))
            items2 = ht.load_hosts(hf)
            self.assertFalse(items2[1].enabled)
            self.assertEqual(items2[1].ip, "10.0.0.5")
            self.assertTrue(ht.toggle_hosts_line(hf, items2[1].line_no))
            self.assertTrue(ht.load_hosts(hf)[1].enabled)


if __name__ == "__main__":
    unittest.main()
