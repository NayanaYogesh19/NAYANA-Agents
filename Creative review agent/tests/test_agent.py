"""Run:  python -m unittest discover tests

Uses a made-up "demo" client, so no real client data is needed or exposed.
"""
import io
import json
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import fitz
from fastapi.testclient import TestClient
from PIL import Image

from agent import checks, config, intake, llm, review, vision
from agent.knowledge import Knowledge

HEADERS = {"X-Requested-With": "creative-review"}


def record(rid, sub, wording, severity="major", authority="official_brand_rule", **extra):
    return {"id": rid, "subcategory": sub, "title": rid, "wording": wording, "severity": severity,
            "authority": authority, "creative_types": ["all"], "platforms": ["all"],
            "sources": [{"doc": "SRC", "page": 1}], **extra}


RECORDS = [
    record("DEM-BRD-1", "colour", ["Brand Purple #7A3FF2", "Brand Navy #10243E"]),
    record("DEM-BRD-2", "typography", ["Montserrat Bold for headings", "Inter for paragraphs"]),
    record("DEM-BRD-3", "logo", "The logo must not be stretched.", "critical"),
    record("DEM-NAM-1", "product_name", "NovaGrid AI", "critical", match="exact_name"),
    record("DEM-NAM-2", "product_name", "Orbit Shield AI", "critical", match="exact_name"),
    record("DEM-NAM-3", "tagline", "Smart Control. Without Guesswork.", match="exact_name"),
    record("DEM-NAM-4", "industry", "Energy & Utilities", "minor", match="industry_name"),
    record("DEM-REQ-1", "collected_requirement", "Keep it short.", "critical", "pending_verification"),
    record("DEM-ACC-1", "accessibility", "4.5:1 for text.", "suggestion", "external_advice"),
    record("DEM-COMP-1", "competitor", "Another company.", category="competitor_reference"),
]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        client = self.tmp / "knowledge" / "demo"
        (client / "records").mkdir(parents=True)
        (client / "client.yaml").write_text('client_id: "DEM"\nname: "Demo"\nstatus: "active"\n', encoding="utf-8")
        (client / "records" / "all.yaml").write_text(json.dumps({"records": RECORDS}), encoding="utf-8")
        self.patches = [mock.patch.object(config, "KNOWLEDGE_DIR", self.tmp / "knowledge"),
                        mock.patch.object(config, "DATA_DIR", self.tmp / "data"),
                        mock.patch.object(config, "OPENROUTER_API_KEY", ""),
                        mock.patch.object(config, "SUPABASE_URL", ""),
                        mock.patch.object(config, "APP_ACCESS_CODE", "")]
        for p in self.patches:
            p.start()
        self.kb = Knowledge("demo")

    def tearDown(self):
        for p in self.patches:
            p.stop()
        for f in self.tmp.rglob("*"):
            if f.is_file():
                f.chmod(0o666)
        shutil.rmtree(self.tmp, ignore_errors=True)


def png(colour="#7A3FF2", size=(1080, 1080)):
    buf = io.BytesIO()
    Image.new("RGB", size, colour).save(buf, "PNG")
    return buf.getvalue()


def pdf(lines):
    doc = fitz.open()
    page = doc.new_page(width=600, height=600)
    for i, (text, colour) in enumerate(lines):
        page.insert_text((40, 80 + i * 40), text, fontsize=16, color=colour)
    return doc.tobytes()


class NameTests(Base):
    def titles(self, text):
        return [f["title"] for f in checks.check_names(self.kb, text)]

    def test_correct_names_pass(self):
        self.assertEqual(self.titles("NovaGrid AI and Orbit Shield AI. Smart Control. Without Guesswork."), [])
        self.assertEqual(self.titles("NOVAGRID AI"), [])
        self.assertEqual(self.titles("visit www.orbitshield.ai or write to x@novagrid.ai"), [])

    def test_wrong_capitals_spacing_and_spelling(self):
        self.assertIn("Wrong capital letters", self.titles("Try NovaGriD AI today")[0])
        self.assertIn("Wrong spacing", self.titles("Try Nova Grid AI today")[0])
        self.assertIn("misspelt", self.titles("Try Orbit Sheild AI today")[0])

    def test_commas_are_part_of_a_name(self):
        self.assertEqual(self.titles("Energy & Utilities, NovaGrid AI, and more."), [])

    def test_one_point_per_mistake(self):
        self.assertEqual(len(self.titles("Meet NovaGriD AI now")), 1)

    def test_tagline_punctuation_and_plain_phrases(self):
        self.assertIn("punctuation", self.titles("Smart Control Without Guesswork.")[0])

    def test_and_instead_of_ampersand_needs_a_person(self):
        found = checks.check_names(self.kb, "Energy and Utilities")
        self.assertEqual([f["kind"] for f in found], ["check"])


class RuleTests(Base):
    def test_advice_and_unapproved_rules_stay_suggestions(self):
        self.assertEqual(self.kb.severity(self.kb.by_id["DEM-REQ-1"]), "suggestion")
        self.assertEqual(self.kb.severity(self.kb.by_id["DEM-ACC-1"]), "suggestion")

    def test_both_brand_fonts_are_known(self):
        self.assertEqual(self.kb.font_families()[0], {"Montserrat", "Inter"})

    def test_competitors_never_judge_a_creative(self):
        self.assertNotIn("DEM-COMP-1", [r["id"] for r in self.kb.rules_for("static_image", "linkedin")])

    def test_ai_cannot_invent_a_rule(self):
        out = vision.validate(self.kb, self.kb.rules_for("static_image", "linkedin"), {"findings": [
            {"rule_id": "DEM-BRD-999", "title": "Made up", "severity": "critical", "verdict": "violation"},
            {"rule_id": "DEM-BRD-3", "title": "Stretched logo", "severity": "critical", "verdict": "violation",
             "box": [100, 100, 2000, 50]}]})
        invented, real = out["findings"]
        self.assertEqual((invented["rule_id"], invented["severity"], invented["label"]),
                         (None, "suggestion", "Reviewer suggestion"))
        self.assertEqual((real["severity"], real["label"]), ("critical", "Guideline violation"))
        self.assertLessEqual(real["box"][0] + real["box"][2], 1)

    def test_never_ready_without_the_visual_review(self):
        self.assertEqual(review.verdict([], ai_ran=False), "incomplete")
        self.assertEqual(review.verdict([], ai_ran=True), "ready")


class UploadTests(Base):
    def test_bad_files_are_refused(self):
        for name, data in [("a.exe", b"MZ"), ("a.png", b"not a png"), ("a.png", b""),
                           ("a.pdf", b"%PDF-garbage")]:
            with self.assertRaises(intake.UploadError, msg=name):
                intake.accept("demo", name, data)

    def test_original_is_kept_byte_for_byte(self):
        data = png()
        meta = intake.accept("demo", "../../evil name.png", data)
        folder = intake.folder_for("demo", meta["id"])
        self.assertEqual((folder / "original.png").read_bytes(), data)
        self.assertNotIn("/", meta["name"])

    def test_pdf_fonts_names_and_contrast(self):
        meta = intake.accept("demo", "a.pdf", pdf([("NovaGriD AI launch", (0, 0, 0)),
                                                   ("pale words here", (0.85, 0.85, 0.85))]))
        result = review.run(self.kb, meta, {"type": "flyer", "platform": "print", "copy": ""})
        titles = " | ".join(f["title"] for f in result["findings"])
        self.assertIn("Off-brand font", titles)
        self.assertIn("NovaGriD AI", titles)
        self.assertIn("Hard to read", titles)
        self.assertEqual(result["verdict"]["key"], "major")


class ApiTests(Base):
    def setUp(self):
        super().setUp()
        import server
        self.http = TestClient(server.app)

    def say(self, sid, text):
        return self.http.post(f"/api/session/{sid}/message", json={"text": text}, headers=HEADERS).json()

    def wait(self, sid):
        for _ in range(200):
            session = self.http.get(f"/api/session/{sid}").json()
            if not session["busy"]:
                return session
            time.sleep(0.05)
        self.fail("review did not finish")

    def upload(self, sid, data, name="post.png"):
        return self.http.post(f"/api/session/{sid}/upload", files={"file": (name, data)}, headers=HEADERS)

    def test_full_conversation_version_compare_and_reports(self):
        sid = self.http.post("/api/session", headers=HEADERS).json()["id"]
        self.assertEqual(self.upload(sid, png("#00AA00")).json()["stage"], "await_type")
        self.assertEqual(self.say(sid, "yes it is a linkedin post")["stage"], "await_copy")
        asked = self.say(sid, "What is the logo rule?")
        self.assertEqual(asked["stage"], "await_copy")
        self.say(sid, "Meet NovaGriD AI")
        first = self.wait(sid)
        self.assertEqual(first["stage"], "done")
        result = first["versions"][0]
        self.assertEqual(result["verdict"]["key"], "major")

        number = next(f["n"] for f in result["findings"] if "NovaGriD" in f["title"])
        self.assertIn("DEM-NAM-1", self.say(sid, f"why #{number}")["messages"][-1]["text"])

        after = self.http.post(f"/api/session/{sid}/dismiss", headers=HEADERS,
                               json={"version": 1, "number": number, "reason": "Quoted on purpose"}).json()
        self.assertNotEqual(after["versions"][0]["verdict"]["key"], "major")

        self.upload(sid, png("#7A3FF2"), "post-v2.png")
        second = self.wait(sid)
        self.assertEqual(len(second["versions"]), 2)
        self.assertTrue(second["versions"][1]["changes"]["fixed"])

        for kind, start in (("html", b"<!doctype"), ("pdf", b"%PDF")):
            self.assertTrue(self.http.get(f"/api/session/{sid}/report/1.{kind}").content.startswith(start))
        self.assertEqual(self.http.get(f"/api/session/{sid}/page/1/1").headers["content-type"], "image/png")
        self.assertEqual(len(self.http.get("/api/history").json()), 1)

    def test_posts_from_other_sites_and_bad_ids_are_refused(self):
        self.assertEqual(self.http.post("/api/session").status_code, 403)
        self.assertEqual(self.http.get("/api/session/../../x").status_code, 404)
        self.assertEqual(self.http.get("/api/history?client=../..").status_code, 404)

    def test_access_code(self):
        with mock.patch.object(config, "APP_ACCESS_CODE", "open-sesame"):
            self.assertEqual(self.http.get("/api/info").status_code, 401)
            self.assertEqual(self.http.post("/api/login", json={"code": "no"}, headers=HEADERS).status_code, 401)
            self.http.post("/api/login", json={"code": "open-sesame"}, headers=HEADERS)
            self.assertEqual(self.http.get("/api/info").status_code, 200)

    def test_ai_review_is_merged_and_failure_is_reported(self):
        meta = intake.accept("demo", "post.png", png())
        context = {"type": "static_image", "platform": "linkedin", "copy": ""}
        answer = json.dumps({"pages": [{"page": 1, "text": "Meet Orbit Sheild AI"}], "summary": "Close.",
                             "findings": [], "passed": ["DEM-BRD-3"]})
        with mock.patch.object(config, "OPENROUTER_API_KEY", "test"):
            with mock.patch.object(llm, "complete", return_value=answer):
                result = review.run(self.kb, meta, context)
            self.assertTrue(result["ai_ran"])
            self.assertIn("read from the image", result["findings"][0]["detail"])
            with mock.patch.object(llm, "complete", side_effect=llm.LLMError("the key was rejected")):
                result = review.run(self.kb, meta, context)
        self.assertEqual(result["verdict"]["key"], "incomplete")
        self.assertIn("did not run", result["notes"][0])


if __name__ == "__main__":
    unittest.main()
