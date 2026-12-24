from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import visio_tree_export as v


class VisioTreeTests(unittest.TestCase):
    def sample_nodes(self):
        return {
            "0": v.TreeNode("0", "TOP.asm", "ASSEMBLY", "", 0),
            "0.1": v.TreeNode("0.1", "13812421_insert_text.asm", "ASSEMBLY", "0", 1),
            "0.1.1": v.TreeNode("0.1.1", "LOW_VALUE.prt", "PART", "0.1", 2),
            "0.1.2": v.TreeNode("0.1.2", "MID.asm", "ASSEMBLY", "0.1", 2),
            "0.1.2.6": v.TreeNode("0.1.2.6", "13810001-001.prt", "PART", "0.1.2", 3),
            "0.2": v.TreeNode("0.2", "OTHER.asm", "ASSEMBLY", "0", 1),
            "0.2.4": v.TreeNode("0.2.4", "13817000_WIDGET.prt", "PART", "0.2", 2),
        }

    def test_drawing_prefix_boundary(self):
        self.assertTrue(v.model_matches_drawing("13810001-001.PRT", "13810001.DRW"))
        self.assertTrue(v.model_matches_drawing("13812421_insert_text.ASM", "13812421.DRW"))
        self.assertFalse(v.model_matches_drawing("138100011.PRT", "13810001.DRW"))

    def test_selection_retains_ancestors(self):
        cfg = v.merge_visio_config({"visio": {"high_value_substrings": ["13810001"]}})
        spec = v.build_tree_spec("TOP.asm", self.sample_nodes(), [], cfg)
        paths = {n.path for n in spec.nodes}
        self.assertEqual(paths, {"0", "0.1", "0.1.2", "0.1.2.6"})
        self.assertTrue(next(n for n in spec.nodes if n.path == "0.1.2.6").high_value)
        self.assertFalse(next(n for n in spec.nodes if n.path == "0.1.2").high_value)

    def test_drawing_and_config_selection(self):
        cfg = v.merge_visio_config(
            {"visio": {"high_value_substrings": ["13817000"], "match_workspace_drawings": True}}
        )
        spec = v.build_tree_spec(
            "TOP.asm",
            self.sample_nodes(),
            ["13812421.DRW", "13810001.DRW"],
            cfg,
        )
        selected = {n.path for n in spec.nodes if n.high_value}
        self.assertEqual(selected, {"0.1", "0.1.2.6", "0.2.4"})

    def test_same_depth_same_row(self):
        cfg = v.merge_visio_config(
            {"visio": {"high_value_substrings": ["13810001", "13817000"]}}
        )
        spec = v.build_tree_spec("TOP.asm", self.sample_nodes(), [], cfg)
        by_path = {n.path: n for n in spec.nodes}
        # 0.1.2 and 0.2.4 are both depth 2.
        self.assertEqual(by_path["0.1.2"].depth, by_path["0.2.4"].depth)
        self.assertAlmostEqual(by_path["0.1.2"].y, by_path["0.2.4"].y)

    def test_svg_and_tree_spec_output(self):
        cfg = v.merge_visio_config({"visio": {"high_value_substrings": ["13810001"]}})
        spec = v.build_tree_spec("TOP.asm", self.sample_nodes(), [], cfg)
        with tempfile.TemporaryDirectory() as td:
            svg = v.write_svg_preview(spec, Path(td) / "tree.svg")
            js = v.write_tree_spec(spec, Path(td) / "tree.tree.json")
            self.assertTrue(svg.exists())
            self.assertTrue(js.exists())
            text = svg.read_text(encoding="utf-8")
            self.assertIn("13810001-001.prt", text)
            data = json.loads(js.read_text(encoding="utf-8"))
            self.assertIn({"from": "0.1.2", "to": "0.1.2.6"}, data["edges"])


if __name__ == "__main__":
    unittest.main()
