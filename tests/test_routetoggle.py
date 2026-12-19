from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from route_core import (
    RouteEntry,
    RouteViewItem,
    apply_route_update,
    build_route_mod_cmd,
    disable_route,
    enable_route,
    format_genmask,
    genmask_to_prefix,
    load_mask_file,
    merge_routes,
    parse_route_table,
    prefix_to_genmask,
    save_mask_file,
    shift_genmask,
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

    def test_parse_empty(self) -> None:
        self.assertEqual(parse_route_table("no header\n"), [])


class MaskFileTests(unittest.TestCase):
    def test_roundtrip(self) -> None:
        entries = parse_route_table(SAMPLE_ROUTE_N)[:2]
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "route.mask"
            save_mask_file(path, entries)
            loaded = load_mask_file(path)
            self.assertEqual([e.key() for e in loaded], [e.key() for e in entries])
            text = path.read_text(encoding="utf-8")
            self.assertIn("# routetoggle mask file", text)

    def test_missing_file(self) -> None:
        self.assertEqual(load_mask_file("/nonexistent/route.mask"), [])


class MergeAndCmdTests(unittest.TestCase):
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
        # Simulate middle route disabled: gone from kernel, present in mask.
        still_active = [active[0], active[2]]
        masked = [active[1]]
        items = merge_routes(still_active, masked, previous)
        self.assertEqual([i.entry.order_key() for i in items], [e.order_key() for e in active])
        self.assertTrue(items[0].enabled)
        self.assertFalse(items[1].enabled)
        self.assertTrue(items[2].enabled)

    def test_build_del_default(self) -> None:
        e = parse_route_table(SAMPLE_ROUTE_N)[0]
        cmd = build_route_mod_cmd("del", e, [])
        self.assertEqual(cmd[0:3], ["route", "del", "-net"])
        self.assertIn("default", cmd)
        self.assertIn("gw", cmd)
        self.assertIn("172.20.10.1", cmd)
        self.assertIn("dev", cmd)
        self.assertIn("wlp0s20f3", cmd)

    def test_build_add_host(self) -> None:
        e = parse_route_table(SAMPLE_ROUTE_N)[2]
        cmd = build_route_mod_cmd("add", e, [])
        self.assertIn("-host", cmd)
        self.assertNotIn("netmask", cmd)


class ToggleTests(unittest.TestCase):
    def test_disable_saves_mask_and_deletes(self) -> None:
        entry = parse_route_table(SAMPLE_ROUTE_N)[0]
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "route.mask"
            with mock.patch("route_core.run_route_mod") as mod:
                disable_route(entry, path, ["-n"])
                mod.assert_called_once_with("del", entry, ["-n"])
            loaded = load_mask_file(path)
            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0].key(), entry.key())

    def test_disable_rolls_back_mask_on_failure(self) -> None:
        entry = parse_route_table(SAMPLE_ROUTE_N)[0]
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "route.mask"
            with mock.patch(
                "route_core.run_route_mod", side_effect=OSError("permission denied")
            ):
                with self.assertRaises(OSError):
                    disable_route(entry, path, [])
            self.assertEqual(load_mask_file(path), [])

    def test_enable_adds_and_removes_mask(self) -> None:
        entry = parse_route_table(SAMPLE_ROUTE_N)[0]
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "route.mask"
            save_mask_file(path, [entry])
            with mock.patch("route_core.run_route_mod") as mod:
                enable_route(entry, path, [])
                mod.assert_called_once_with("add", entry, [])
            self.assertEqual(load_mask_file(path), [])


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


def _load_routetoggle():
    try:
        import routetoggle  # type: ignore[import-not-found]
        return routetoggle
    except ModuleNotFoundError:
        import importlib.machinery
        import importlib.util

        src = Path(__file__).resolve().parent.parent / "src" / "routetoggle.py.in"
        loader = importlib.machinery.SourceFileLoader("routetoggle", str(src))
        spec = importlib.util.spec_from_loader("routetoggle", loader)
        assert spec is not None
        mod = importlib.util.module_from_spec(spec)
        import sys
        sys.modules["routetoggle"] = mod
        loader.exec_module(mod)
        return mod


class CliParseTests(unittest.TestCase):
    def test_parse_options(self) -> None:
        rt = _load_routetoggle()

        opt = rt.parse_args(["-n", "-e", "--extend", "-F", "-m", "/tmp/x.mask"])
        assert not isinstance(opt, int)
        self.assertIn("-n", opt.route_opts)
        self.assertIn("-ee", opt.route_opts)
        self.assertIn("-F", opt.route_opts)
        self.assertEqual(opt.mask_file, "/tmp/x.mask")

    def test_help_returns_zero(self) -> None:
        import io
        from unittest import mock

        rt = _load_routetoggle()

        buf = io.StringIO()
        with mock.patch.object(rt.sys, "stdout", buf):
            self.assertEqual(rt.parse_args(["--help"]), 0)
        self.assertIn("Usage: routetoggle", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
