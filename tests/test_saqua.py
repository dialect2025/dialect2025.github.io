# -*- coding: utf-8 -*-

"""Tests for the SAQUA release package."""

import argparse
import os
import sys
import unittest

import pandas

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import saqua_ipa
import saqua_map
import saqua_web


class BundledMapTest(unittest.TestCase):
    """The release must always carry a complete standard China map."""

    def test_boundary_file_is_bundled(self):
        self.assertTrue(os.path.exists(saqua_map.DEFAULT_BOUNDARY))
        self.assertEqual(saqua_map.default_boundary(), saqua_map.DEFAULT_BOUNDARY)

    def test_boundary_covers_taiwan_and_south_china_sea(self):
        boundary = saqua_map.load_boundary()
        adcodes = set(boundary["adcode"].astype(str))
        self.assertIn("710000", adcodes)
        self.assertIn("460000", adcodes)

        land, dash = saqua_map.split_dash_line(boundary)
        dashes = dash.explode(index_parts=False)
        self.assertEqual(len(dashes), 10)
        south = dashes.total_bounds
        self.assertLess(south[1], 5.0)

    def test_south_china_sea_inset_rule(self):
        self.assertTrue(saqua_map.needs_south_china_sea_inset((73, 136, 17, 54)))
        self.assertFalse(
            saqua_map.needs_south_china_sea_inset((110, 118, 20, 26))
        )

    def test_parser_drops_basemap_switches(self):
        parser = saqua_map.build_parser()
        subparsers = next(
            action
            for action in parser._actions
            if isinstance(action, argparse._SubParsersAction)
        )
        for mode in ("001", "002", "003"):
            help_text = subparsers.choices[mode].format_help()
            self.assertNotIn("--boundary", help_text)
            self.assertNotIn("--no-inset", help_text)
            self.assertIn("--map-approval", help_text)


class WebFormTest(unittest.TestCase):
    """The web form must not offer options that omit Taiwan or the sea."""

    def test_page_has_no_basemap_switch(self):
        page = saqua_web.render_page()
        self.assertNotIn('name="boundary"', page)
        self.assertNotIn("no_inset", page)
        self.assertIn("南海诸岛", page)
        self.assertIn("审图号", page)

    def test_build_argv_ignores_stale_map_fields(self):
        form = {
            "mode": "001",
            "group_a": "端",
            "group_b": "透",
            "group_c": "斗",
            "boundary": "some.geojson",
            "no_inset": "1",
            "map_approval": "GS(2024)0650号",
        }
        _, argv = saqua_web.build_argv(form, "out")
        self.assertNotIn("--boundary", argv)
        self.assertNotIn("--no-inset", argv)
        self.assertIn("GS(2024)0650号", argv)

    def test_server_parser_has_no_boundary_option(self):
        parser = saqua_web.build_parser()
        self.assertNotIn("--boundary", parser.format_help())


class IpaTest(unittest.TestCase):
    """The bundled IPA parser replaces ``sincomp.preprocess``."""

    def test_parse_splits_syllable(self):
        cleaned = saqua_ipa.clean_ipa(pandas.Series(["pʰa˥"]))
        parsed = saqua_ipa.parse(cleaned)
        self.assertEqual(parsed.loc[0, "initial"], "pʰ")
        self.assertEqual(parsed.loc[0, "final"], "a")
        self.assertEqual(parsed.loc[0, "tone"], "˥")


class McpdictBundleTest(unittest.TestCase):
    """The bundled MCPDict cache must be readable when present."""

    def setUp(self):
        import saqua_mcpdict

        if not os.path.isdir(saqua_mcpdict.mcpdict_dir()):
            self.skipTest("MCPDict cache is not bundled in this checkout")

    def test_dialects_and_tone_map(self):
        from saqua_mcpdict import load_dialects, load_tone_map, mcpdict_dir

        dialects = load_dialects(mcpdict_dir())
        self.assertIn("did", dialects.index.names)
        self.assertTrue(len(dialects) > 0)
        tones = load_tone_map(mcpdict_dir())
        self.assertIn("tone_category", tones.columns)
        self.assertGreater(len(tones), 0)

    def test_readings(self):
        from saqua_mcpdict import MCPDictReadings

        dialects = MCPDictReadings()
        dids = list(dialects.metadata.index[:2])
        readings = dialects.load(["端"], dids)
        self.assertIn("character", readings.columns)
        self.assertIn("initial", readings.columns)


if __name__ == "__main__":
    unittest.main()
