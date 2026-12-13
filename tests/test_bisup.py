import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from xml.etree import ElementTree as ET

SKILL = Path(__file__).resolve().parents[1] / "skills/to-bisup-diagram-archi"
EX = SKILL / "examples"
sys.path.insert(0, str(SKILL / "scripts"))

from acceptance import source_check, verify_pixels
from archi_io import XSI, kind, read_model, serialize
from bisup import compile_model, export_png, main
from model import parse, semantic
from qa import assess


def sample(name="stock"):
    return json.loads((EX / f"{name}.json").read_text(encoding="utf8"))


class TestCompiler(unittest.TestCase):
    def test_reproducible_and_complete(self):
        xml, report = compile_model(sample())
        self.assertEqual(xml.replace(b"\r\n", b"\n"), (EX/"stock.archimate").read_bytes().replace(b"\r\n", b"\n"))
        self.assertEqual((report["errors"], report["warnings"]), ([], []))
        self.assertEqual((report["elements"], report["relationships"], report["visible_lines"]), (42, 54, 31))
        m = read_model(xml)
        self.assertEqual([m.blocks[i].name for i in m.rows[0]], [o["name"] for o in sample()["steps"]])
        self.assertEqual(sum(b.manual for b in m.blocks.values()), 1)
        self.assertEqual(len([e for e in m.edges if e[1] == "Triggering"]), 6)

    def test_jgs_rejects_wrong_relationship(self):
        m = parse(sample())
        m.edges.append(("s1", "Serving", "portal"))
        errors, _ = semantic(m)
        self.assertTrue(any("not a permitted pattern" in e for e in errors))

    def test_bad_input(self):
        for mutate in [
            lambda d: d["steps"][0].update(id="s2"),
            lambda d: d["application_services"][0].update(providers=["missing"]),
            lambda d: d["technology_services"][1].update(consumers=["s3"]),
            lambda d: d["technology_services"][0].update(consumers=[]),
            lambda d: d["applications"][0].update(name=" "),
            lambda d: d["steps"][0].update(manual=True),
            lambda d: d["devices"][0]["children"][0].update(type="ApplicationComponent"),
            lambda d: d.update(links=[["lan", "pc"], ["pc", "lan"]]),
            lambda d: d.update(links=[["lan", "router"]]),
            lambda d: d.update(unknown=[]),
        ]:
            d = sample()
            mutate(d)
            with self.assertRaises(ValueError):
                compile_model(d)

    def test_branch_and_return(self):
        data = sample()
        data["transitions"] = [["s1","s2"], ["s2","s3"], ["s2","s4"], ["s3","s5"],
                               ["s4","s5"], ["s5","s6"], ["s6","s7"], ["s7","s6"]]
        xml, report = compile_model(data)
        self.assertFalse(report["errors"], report)
        m = read_model(xml)
        self.assertEqual(sum(r == "Triggering" for a, r, b in m.edges), 8)
        self.assertNotIn((m.rows[0][2], "Triggering", m.rows[0][3]), m.edges)

    def test_minimal_and_wide_labels(self):
        text = (SKILL/"references/input.md").read_text(encoding="utf8")
        data = json.loads(text.split("```json")[1].split("```")[0])
        data["steps"][0]["name"] = "Оформление & подтверждение <заявки> по правилам " * 3
        xml, report = compile_model(data)
        self.assertFalse(report["errors"] + report["warnings"])
        self.assertIn(b"&amp;", xml)
        self.assertNotIn(b"&amp;amp;", xml)

    def test_missing_step_or_lost_link(self):
        xml, _ = compile_model(sample())
        data = sample()
        data["steps"][0]["name"] = "Новый этап"
        with self.assertRaises(ValueError):
            source_check(xml, data)
        data = sample()
        data["links"].pop()
        with self.assertRaises(ValueError):
            source_check(xml, data)

    def test_186_visual_objects_including_nested_items(self):
        data = sample()
        for n in range(141):
            device = data["devices"][n % 3]
            device["children"][0]["children"].append(
                dict(id=f"file{n}", name=f"Документ {n}", type="Artifact"))
        xml, report = compile_model(data)
        self.assertEqual(len(read_model(xml).blocks), 186)
        self.assertFalse(report["errors"] + report["warnings"])

    def test_dense_example_stays_draft(self):
        xml, report = compile_model(sample("repair"))
        self.assertFalse(report["errors"])
        self.assertGreaterEqual(len(report["crossings"]), 2)
        with tempfile.TemporaryDirectory() as t, redirect_stdout(io.StringIO()) as out:
            path = Path(t)/"draft.archimate"
            path.write_bytes(xml)
            self.assertEqual(len(read_model(xml).edges), len(parse(sample("repair")).edges))
            self.assertEqual(main(["check", str(path), "--strict"]), 1)
            self.assertEqual(json.loads(out.getvalue())["status"], "draft")
            self.assertEqual(main(["accept", str(path), "--source", str(EX/"repair.json"),
                                   "--archi", "unused", "--reviewed-png", "unused"]), 1)

    def test_cli_protects_files(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            p = Path(tmp)/"модель.archimate"
            args = ["build", str(EX/"stock.json"), str(p)]
            self.assertEqual(main(args), 0)
            self.assertTrue(p.with_suffix(".qa.json").exists())
            p.write_bytes(b"existing user file")
            self.assertEqual(main(args), 2)
            self.assertEqual(p.read_bytes(), b"existing user file")


class TestVisualContract(unittest.TestCase):
    def setUp(self):
        self.xml = (EX/"stock.archimate").read_bytes()
        self.root = ET.fromstring(self.xml)

    def check_fault(self, root):
        try:
            return bool(assess(read_model(ET.tostring(root)))["errors"])
        except ValueError:
            return True

    def test_palette_and_banners(self):
        for typ, color in [("Group", "#eff8fa"), ("DiagramObject", "#a4ebb8"),
                           ("DiagramObject", "#aad1ff"), ("DiagramObject", "#f8f9fa")]:
            root = ET.fromstring(self.xml)
            next(o for o in root.iter("child") if kind(o) == typ).set("fillColor", color)
            self.assertTrue(self.check_fault(root))
        view = next(e for e in self.root.iter("element") if kind(e) == "ArchimateDiagramModel")
        ET.SubElement(view, "child", {XSI: "archimate:Note", "name": "TO-BE", "id": "banner"})
        self.assertTrue(self.check_fault(self.root))

    def test_swapped_steps(self):
        proc = next(c for c in self.root.iter("child") if len(c.findall("child")) == 7)
        a, b = proc.findall("child")[:2]
        aa, bb = a.find("bounds"), b.find("bounds")
        aa.attrib["x"], bb.attrib["x"] = bb.get("x"), aa.get("x")
        self.assertTrue(self.check_fault(self.root))
        with self.assertRaises(ValueError):
            source_check(ET.tostring(self.root), sample())

    def test_moved_service_and_overlap(self):
        view = next(e for e in self.root.iter("element") if kind(e) == "ArchimateDiagramModel")
        group = next(e for e in view if e.get("name") == "Слой приложений")
        service = next(e for e in view if kind(e) == "DiagramObject")
        view.remove(service)
        group.append(service)
        self.assertTrue(self.check_fault(self.root))
        m = read_model(self.xml)
        a, b = m.rows[2][:2]
        m.blocks[a].x = m.blocks[b].x
        self.assertTrue(any("Наложение" in msg for msg in assess(m)["errors"]))

    def test_terminal_at_tab_edge(self):
        m = read_model(self.xml)
        edge = next(e for e in m.routes if e[1] == "Realization" and
                    m.blocks[e[0]].name == "Складская система")
        m.routes[edge][0] = m.blocks["@application"].cx, m.routes[edge][0][1]
        self.assertTrue(any("вкладки" in msg for msg in assess(m)["errors"]))

    def test_line_color_and_type(self):
        for attr, val in [("lineColor", "#ee0000"), ("lineStyle", "2"), ("lineWidth", "4"),
                          ("source", "orphan"), ("target", "orphan")]:
            root = ET.fromstring(self.xml)
            next(root.iter("sourceConnection")).set(attr, val)
            self.assertTrue(self.check_fault(root))
        for rel in ("Realization", "Serving", "Triggering"):
            root = ET.fromstring(self.xml)
            e = next(o for o in root.iter("element") if kind(o) == rel+"Relationship")
            e.set(XSI, "archimate:AssociationRelationship")
            self.assertTrue(self.check_fault(root))

    def test_reversed_ends_and_lost_reverse_reference(self):
        e = next(o for o in self.root.iter("element") if kind(o) == "ServingRelationship")
        e.attrib["source"], e.attrib["target"] = e.get("target"), e.get("source")
        self.assertTrue(self.check_fault(self.root))
        root = ET.fromstring(self.xml)
        next(o for o in root.iter("child") if o.get("targetConnections")).set("targetConnections", "")
        self.assertTrue(self.check_fault(root))

    def test_bad_bend_and_path_through_element(self):
        next(self.root.iter("bendpoint")).set("endY", "700")
        self.assertTrue(self.check_fault(self.root))
        m = read_model(self.xml)
        a, r, b = next(e for e in m.routes if e[1] == "Serving")
        obstacle = m.blocks[m.rows[0][-1]]
        m.routes[a, r, b] = [(m.blocks[a].cx, obstacle.cy), (obstacle.cx, obstacle.cy)]
        self.assertTrue(any("через блок" in msg for msg in assess(m)["errors"]))

    def test_reviewed_image(self):
        try:
            import PIL
        except ImportError:
            self.skipTest("Pillow is only needed for pixel tests")
        m = read_model(self.xml)
        png = (EX/"stock.png").read_bytes()
        result = verify_pixels(m, png, png)
        self.assertEqual((result["fills"], result["terminals"]), (45, 31))
        edge = next(e for e in m.routes if e[1] == "Realization")
        m.routes[edge[0], "Serving", edge[2]] = m.routes.pop(edge)
        with self.assertRaisesRegex(ValueError, "наконечник"):
            verify_pixels(m, png, png)

    @unittest.skipUnless(os.getenv("ARCHI_EXE"), "Set ARCHI_EXE for a native round trip")
    def test_native_export(self):
        png = export_png(os.environ["ARCHI_EXE"], self.xml)
        try:
            import PIL
        except ImportError:
            self.skipTest("Pillow required for native pixel comparison")
        self.assertEqual(verify_pixels(read_model(self.xml), png, png)["terminals"], 31)


if __name__ == "__main__":
    unittest.main()
