"""Run:  python -m unittest discover tests

Uses a made-up "demo" client, so no real client data is needed or exposed.
"""
import importlib.util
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
from PIL import Image, ImageDraw

from agent import chat, checks, config, intake, llm, review, vision, logo, photos
from agent.knowledge import Knowledge

HEADERS = {"X-Requested-With": "creative-review", "X-Account-Id": "DEM"}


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

    def test_and_instead_of_ampersand_is_a_decided_finding(self):
        found = checks.check_names(self.kb, "Energy and Utilities")
        self.assertEqual([(f["kind"], f["severity"]) for f in found], [("violation", "minor")])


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


class RemovedExampleTests(Base):
    def test_a_removed_example_is_not_used_again(self):
        folder = self.tmp / "knowledge" / "demo"
        (folder / "good.png").write_bytes(png())
        (folder / "references.yaml").write_text(json.dumps({"assets": [{
            "id": "A1", "file": "good.png", "title": "Good post", "creative_type": "static_image",
            "verdict": "approved_example", "approval_status": "approved"}]}), encoding="utf-8")
        (folder / "records" / "ref.yaml").write_text(json.dumps({"records": [
            record("DEM-REF-1", "layout", "Follow the good post.", reference_files=["good.png"])]}), encoding="utf-8")
        kb = Knowledge("demo")
        self.assertEqual(len(vision._examples(kb, "static_image")), 1)
        self.assertIn("DEM-REF-1", kb.by_id)
        self.assertTrue(kb.remove_example("A1"))
        kb = Knowledge("demo")
        self.assertEqual(vision._examples(kb, "static_image"), [])
        self.assertNotIn("DEM-REF-1", kb.by_id)
        self.assertTrue((folder / "good.png").is_file())
        kb.restore_examples()
        self.assertIn("DEM-REF-1", Knowledge("demo").by_id)


class GradientTests(Base):
    def test_a_flat_colour_is_not_the_gradient(self):
        light, deep = (224, 241, 251), (128, 202, 238)
        fade = Image.new("RGB", (200, 200))
        fade.putdata([tuple(round(a + (b - a) * x / 199) for a, b in zip(light, deep))
                      for _ in range(200) for x in range(200)])
        fade.save(self.tmp / "fade.png")
        Image.new("RGB", (200, 200), (208, 235, 254)).save(self.tmp / "flat.png")
        good = checks._off_gradient(self.tmp / "fade.png", [light, deep])
        flat = checks._off_gradient(self.tmp / "flat.png", [light, deep])
        self.assertTrue(good[0] >= .9 and good[1] >= .1 and good[2] >= .08)
        self.assertLess(flat[2], .08)


class TypographyTests(Base):
    """Type is measured from the pixels: size, contrast, hierarchy and margins."""
    RULES = [
        {"id": "T-1", "check": "typography", "metric": "min_size", "params": {"min_px": 20}},
        {"id": "T-2", "check": "typography", "metric": "contrast",
         "params": {"normal": 4.5, "large": 3.0, "large_px": 36, "accents": ["#16AEFB"], "accent_min": 2.0}},
        {"id": "T-3", "check": "typography", "metric": "hierarchy", "params": {"headline_ratio": 1.4, "max_sizes": 5}},
        {"id": "T-4", "check": "typography", "metric": "margin", "params": {"edge_pct": 4}},
    ]

    def page(self, lines, background=(232, 245, 252), size=(1080, 1080)):
        from PIL import ImageFont
        img = Image.new("RGB", size, background)
        draw = ImageDraw.Draw(img)
        for x, y, px, colour, text in lines:
            draw.text((x, y), text, fill=colour, font=ImageFont.truetype("arialbd.ttf", px))
        path = self.tmp / "t.png"
        img.save(path)
        return path

    def run_check(self, path):
        found, with_text = checks.check_typography(self.kb, self.RULES, [path])
        return {f["rule_id"] for f in found}, with_text

    def test_a_well_set_post_passes(self):
        ids, n = self.run_check(self.page([(80, 120, 90, (0, 40, 104), "AI Trust and Safety"),
                                           (80, 300, 40, (10, 20, 50), "Trust is built continuously while it runs."),
                                           (80, 380, 40, (10, 20, 50), "It is earned every single day it operates.")]))
        self.assertEqual((ids, n), (set(), 1))

    def test_small_pale_text_fails_size_and_contrast(self):
        ids, _ = self.run_check(self.page([(80, 120, 90, (0, 40, 104), "AI Trust and Safety"),
                                           (80, 500, 15, (190, 200, 210), "Terms apply. Read the small print here today.")]))
        self.assertIn("T-1", ids)
        self.assertIn("T-2", ids)

    def test_no_headline_and_text_at_the_edge(self):
        same = [(80, 100 + 120 * i, 44, (10, 20, 50), "Every line here is the same size") for i in range(4)]
        ids, _ = self.run_check(self.page(same))
        self.assertIn("T-3", ids)
        ids, _ = self.run_check(self.page([(8, 120, 60, (10, 20, 50), "Text hard against the edge")]))
        self.assertIn("T-4", ids)

    def test_a_page_with_no_text_is_not_measured(self):
        ids, n = self.run_check(self.page([]))
        self.assertEqual((ids, n), (set(), 0))


class LogoTests(Base):
    def test_the_logo_is_read_against_its_background(self):
        art = Image.new("RGBA", (300, 80), (0, 0, 0, 0))
        draw = ImageDraw.Draw(art)
        draw.ellipse((0, 0, 79, 79), outline=(20, 40, 100, 255), width=12)
        for x in (100, 140, 200, 250):
            draw.rectangle((x, 15, x + 25, 65), fill=(20, 40, 100, 255))
        art.save(self.tmp / "art.png")

        def post(background, ink):
            page = Image.new("RGB", (800, 800), background)
            small = art.resize((240, 64))
            page.paste(Image.new("RGB", small.size, ink), (50, 50), small.getchannel("A"))
            page.save(self.tmp / "post.png")
            return logo.find(self.tmp / "post.png", self.tmp / "art.png")

        good = post((225, 240, 251), (0, 40, 104))
        self.assertTrue(good["score"] > .72 and good["dark"] and good["background"] >= 128)
        white = post((0, 40, 104), (255, 255, 255))
        self.assertTrue(white["score"] > .72 and not white["dark"] and white["background"] < 128)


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
        self.assertEqual(self.upload(sid, png("#00AA00")).status_code, 409)  # rules not saved yet
        saved = self.http.post(f"/api/session/{sid}/rules", headers=HEADERS, json={
            "changed": [{"id": "DEM-BRD-3", "text": "Never stretch the logo."}],
            "added": [{"title": "Calm", "text": "Keep it calm."}]})
        self.assertTrue(saved.json()["rules_ok"])
        kb = Knowledge("demo")
        self.assertEqual(kb.by_id["DEM-BRD-3"]["wording"], "Never stretch the logo.")
        self.assertEqual(kb.by_id["DEM-USER-001"]["title"], "Calm")
        self.assertEqual(self.upload(sid, png("#00AA00")).json()["stage"], "await_type")
        self.assertEqual(self.say(sid, "yes it is a linkedin post")["stage"], "await_poster")
        self.assertEqual(self.say(sid, "Company page post")["stage"], "await_copy")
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
        self.assertEqual(self.http.get("/api/history?account=../..").status_code, 404)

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


class PeopleAndImageryTests(Base):
    def setUp(self):
        super().setUp()
        folder = self.tmp / "knowledge" / "demo" / "records"
        base = {"category": "people", "subcategory": "person", "authority": "team_rule", "check": "person",
                "severity": "major", "creative_types": ["all"], "platforms": ["all"], "sources": [{"doc": "x"}]}
        (folder / "people.yaml").write_text(json.dumps({"records": [
            {**base, "id": "DEM-PPL-0", "title": "Confirm people", "wording": "Compare with the profile."},
            {**base, "id": "DEM-PPL-1", "title": "Ada Lovelace", "wording": "To confirm.", "names": ["Ada Lovelace"],
             "profile": "https://example.com/ada"},
            {**base, "id": "DEM-PPL-2", "title": "Grace Hopper", "wording": "Read.", "names": ["Grace Hopper"],
             "confirmed_name": "Grace Hopper", "profile": "https://example.com/grace",
             "status": "name confirmed"}]}), encoding="utf-8")
        self.kb = Knowledge("demo")

    def run_ai(self, answer):
        meta = intake.accept("demo", "post.png", png())
        context = {"type": "static_image", "platform": "linkedin", "copy": ""}
        with mock.patch.object(config, "OPENROUTER_API_KEY", "test"):
            with mock.patch.object(llm, "complete", return_value=json.dumps(answer)):
                return review.run(self.kb, meta, context)

    def test_a_named_person_is_never_passed(self):
        result = self.run_ai({"pages": [{"page": 1, "text": "Talk by Ada Lovelace"}], "summary": "ok", "findings": [],
                              "imagery": {"present": False, "items": []}, "people": [{"name": "Ada Lovelace", "photo": False}]})
        titles = [f["title"] for f in result["findings"]]
        self.assertIn("Name not confirmed: Ada Lovelace's profile has not been read", titles)
        self.assertNotEqual(result["verdict"]["key"], "ready")
        copy = next(c for c in result["scorecard"] if c["key"] == "copy")
        self.assertNotEqual(copy["state"], "pass")

    def test_a_confirmed_name_passes_but_a_title_and_photo_are_not_confirmed(self):
        said = {"pages": [{"page": 1, "text": "Grace Hopper, Admiral"}], "summary": "ok", "findings": [],
                "imagery": {"present": True, "items": ["photo"]},
                "people": [{"name": "Grace Hopper", "title": "Admiral", "photo": True}]}
        titles = [f["title"] for f in self.run_ai(said)["findings"]]
        self.assertFalse(any("Name not confirmed: Grace" in t or "Name differs" in t for t in titles))
        self.assertTrue(any(t.startswith("Job title not confirmed") for t in titles))
        self.assertTrue(any(t.startswith("Photo not confirmed") for t in titles))
        self.assertNotEqual(self.run_ai(said)["verdict"]["key"], "ready")
        folder = self.tmp / "knowledge" / "demo" / "people-photos"
        folder.mkdir()
        (folder / "DEM-PPL-2.jpg").write_bytes(png())
        with mock.patch.object(photos, "used", return_value=set()):
            wrong = next(f for f in self.run_ai(said)["findings"] if f["title"].startswith("Photo is not the approved"))
        self.assertEqual((wrong["photo_of"], wrong["kind"]), ("DEM-PPL-2", "violation"))
        with mock.patch.object(photos, "used", return_value={"DEM-PPL-2"}):
            right = self.run_ai(said)
        self.assertFalse(any(f["title"].startswith("Photo") for f in right["findings"]))
        self.assertTrue(any(n.startswith("Photo confirmed") for n in right["notes"]))
        self.assertIsNone(Knowledge("demo").person_photo("DEM-BRD-1"))
        said["pages"][0]["text"] = "Grace Hoper"
        again = [f["title"] for f in self.run_ai(said)["findings"]]
        self.assertTrue(any(t.startswith("Name differs from the profile") for t in again))

    def test_a_misspelt_or_unknown_person_is_raised(self):
        result = self.run_ai({"pages": [{"page": 1, "text": "Ada Lovelase and Bob Smith"}], "summary": "ok", "findings": [],
                              "imagery": {"present": False, "items": []},
                              "people": [{"name": "Bob Smith", "photo": False}]})
        titles = " | ".join(f["title"] for f in result["findings"])
        self.assertIn("Name not confirmed: Ada Lovelace", titles)
        self.assertIn("Bob Smith is not in the knowledge profiles", titles)

    def test_a_photo_of_a_person_needs_a_profile_check(self):
        result = self.run_ai({"pages": [{"page": 1, "text": "Hello"}], "summary": "ok", "findings": [],
                              "imagery": {"present": True, "items": ["photo of a man"]},
                              "people": [{"name": None, "photo": True}]})
        self.assertTrue(any(f["category"] == "imagery" and f["kind"] == "violation" for f in result["findings"]))

    def test_a_personal_post_needs_a_name_and_a_designation(self):
        nobody = checks.check_people(self.kb, {1: "Big news"}, [], posted_as="person")
        self.assertIn("Personal profile post with no name on it", [f["title"] for f in nobody])
        self.assertEqual(checks.check_people(self.kb, {1: "Big news"}, [], posted_as="company"), [])
        rec = self.kb.by_id["DEM-PPL-2"]
        rec["job_title"] = "Rear Admiral"
        missing = checks.check_people(self.kb, {1: "Grace Hopper"}, [], posted_as="company")
        self.assertIn("Designation missing or wrong for Grace Hopper", [f["title"] for f in missing])
        self.assertEqual(checks.check_people(self.kb, {1: "Grace Hopper, Rear Admiral"}, [], posted_as="person"), [])

    def test_the_approved_photo_is_found_and_another_is_not(self):
        import random
        rng = random.Random(1)
        def picture(name):
            img = Image.new("RGB", (400, 400), "white")
            draw = ImageDraw.Draw(img)
            for _ in range(60):
                x, y = rng.randrange(100, 300), rng.randrange(60, 270)
                draw.ellipse((x, y, x + rng.randrange(15, 60), y + rng.randrange(15, 60)),
                             fill=tuple(rng.randrange(256) for _ in range(3)))
            img.save(self.tmp / name)
            return self.tmp / name
        one, other = picture("one.png"), picture("other.png")
        page = Image.new("RGB", (1080, 1080), "#E0F1FB")
        page.paste(Image.open(one).resize((320, 320)), (100, 600))
        page.save(self.tmp / "page.png")
        self.assertEqual(photos.used([self.tmp / "page.png"], {"a": one, "b": other}), {"a"})

    def test_a_printed_name_is_not_taken_for_a_photo(self):
        result = self.run_ai({"pages": [{"page": 1, "text": "Grace Hopper"}], "summary": "ok", "findings": [],
                              "imagery": {"present": True, "items": ["a decorative ring"]},
                              "people": [{"name": "Grace Hopper", "photo": True}]})
        self.assertFalse(any("hoto" in f["title"] for f in result["findings"]))

    def test_a_vague_finding_is_dropped_where_the_rule_asks_for_the_shape_seen(self):
        rules = self.kb.rules_for("static_image", "linkedin")
        next(r for r in rules if r["id"] == "DEM-BRD-3")["report_only_if"] = "infinity|wave"
        said = lambda seen: {"findings": [{"rule_id": "DEM-BRD-3", "title": "Shape", "verdict": "violation",
                                           "observation": seen}]}
        self.assertEqual(vision.validate(self.kb, rules, said("Does not match."))["findings"], [])
        self.assertEqual(len(vision.validate(self.kb, rules, said("It is an infinity sign."))["findings"]), 1)

    def test_every_word_is_read_and_a_doubt_becomes_a_question(self):
        (self.tmp / "knowledge" / "demo" / "records" / "words.yaml").write_text(json.dumps({"records": [
            record("DEM-WRD-1", "voice", "Check every word.", authority="team_rule", check="words")]}), encoding="utf-8")
        self.kb = Knowledge("demo")
        main = json.dumps({"pages": [], "findings": []})
        read = json.dumps({"lines": ["Recieve asdf NovaGrid AI"], "issues": [
            {"word": "the exact word as printed", "type": "spelling", "reason": "Echoed."},
            {"word": "Recieve", "type": "spelling", "suggestion": "Receive", "reason": "Misspelt."},
            {"word": "asdf", "type": "question", "reason": "Looks like leftover text."},
            {"word": "NovaGrid AI", "type": "question", "reason": "Unfamiliar."}]})
        meta = intake.accept("demo", "post.png", png())
        with mock.patch.object(config, "OPENROUTER_API_KEY", "test"):
            with mock.patch.object(llm, "complete", side_effect=[main, read]):
                result = review.run(self.kb, meta, {"type": "static_image", "platform": "linkedin", "copy": ""})
        titles = [f["title"] for f in result["findings"]]
        self.assertIn("Spelling or grammar: “Recieve”", titles)
        self.assertIn("Is “asdf” necessary?", titles)
        self.assertFalse(any("NovaGrid" in t or "exact word" in t for t in titles))
        self.assertNotEqual(result["verdict"]["key"], "ready")
        session = {"id": "0" * 32, "client": "demo", "account_id": "DEM", "versions": [result], "messages": []}
        number = next(f["n"] for f in result["findings"] if f.get("ask"))
        with mock.patch.object(chat, "say"), mock.patch.object(chat.store, "save"), mock.patch.object(chat.store, "mirror_review"):
            chat.answer(session, 1, number, False, "as discussed")
        changed = next(f for f in result["findings"] if f["n"] == number)
        self.assertEqual((changed["title"], changed["kind"]), ("Change “asdf” to “as discussed”", "violation"))
        self.assertEqual(result["wording"], ["Recieve asdf NovaGrid AI"])
        with mock.patch.object(chat, "say"), mock.patch.object(chat.store, "save"), mock.patch.object(chat.store, "mirror_review"):
            chat.confirm_wording(session, 1, {0: ""})
        self.assertTrue(result["wording_confirmed"])
        self.assertEqual(result["findings"][-1]["title"], "Remove “Recieve asdf NovaGrid AI”")
        self.kb.accept_word("asdf")
        self.assertIn("asdf", Knowledge("demo").accepted_words())

    def test_the_team_can_correct_the_website_check(self):
        from unittest import mock
        from agent import chat
        session = {"versions": [{"findings": [], "website": {"url": "demo.ai", "state": "found", "confirmed": False},
                                 "covered": {}, "ai_ran": True}], "messages": []}
        with mock.patch.object(chat.store, "save"), mock.patch.object(chat.store, "mirror_review"), \
                mock.patch.object(chat.review, "refresh", lambda r: r.update(verdict={"label": "x"})), \
                mock.patch.object(chat, "say"):
            chat.confirm_website(session, 1, False)
            point = session["versions"][0]["findings"][0]
            self.assertEqual(point["title"], "Add demo.ai at the bottom left")
            chat.confirm_website(session, 1, True)
            self.assertTrue(point["dismissed"])

    def test_the_website_must_be_at_the_bottom_left(self):
        rec = {**self.kb.by_id["DEM-BRD-3"], "url": "demo.ai", "place": "bottom left"}
        titles = lambda corner, lines: [f["title"] for f in checks.check_website(self.kb, rec, corner, lines)]
        self.assertEqual(titles(True, []), [])
        self.assertEqual(titles(False, ["Visit demo.ai"]), ["Website is not at the bottom left"])
        self.assertEqual(titles(False, ["Hello"]), ["Website is missing: demo.ai"])

    def test_no_picture_is_reported_as_no_image_not_pass(self):
        result = self.run_ai({"pages": [{"page": 1, "text": "Hello"}], "summary": "ok", "findings": [{
            "rule_id": "DEM-BRD-3", "category": "imagery", "verdict": "violation", "severity": "major",
            "title": "Bad picture", "observation": "x", "fix": "y", "page": 1}],
            "imagery": {"present": False, "items": []}, "people": []})
        imagery = next(c for c in result["scorecard"] if c["key"] == "imagery")
        self.assertEqual(imagery["state"], "none")
        self.assertFalse(any(f["category"] == "imagery" for f in result["findings"]))

    def test_an_answer_that_does_not_say_is_not_a_pass(self):
        result = self.run_ai({"pages": [{"page": 1, "text": "Hello"}], "summary": "ok", "findings": []})
        self.assertEqual(next(c for c in result["scorecard"] if c["key"] == "imagery")["state"], "skipped")

    def test_people_never_reach_the_ai_prompt(self):
        seen = []
        meta = intake.accept("demo", "post.png", png())
        with mock.patch.object(config, "OPENROUTER_API_KEY", "test"):
            with mock.patch.object(llm, "complete", side_effect=lambda system, content, *a: seen.append(content) or "{}"):
                review.run(self.kb, meta, {"type": "static_image", "platform": "linkedin", "copy": ""})
        prompt = json.dumps(seen)
        self.assertNotIn("Ada Lovelace", prompt)
        self.assertNotIn("example.com/ada", prompt)


class AccountTests(Base):
    """A second account next to the demo one: nothing may cross between them."""

    def setUp(self):
        super().setUp()
        other = self.tmp / "knowledge" / "other"
        (other / "records").mkdir(parents=True)
        (other / "client.yaml").write_text('client_id: "OTH"\nname: "Other Co"\ninstructions: "Use British English."\n',
                                           encoding="utf-8")
        rules = [record("OTH-BRD-1", "logo", "The Other logo sits top left.", client_id="OTH"),
                 record("DEM-BRD-77", "logo", "A demo logo rule filed in the wrong folder.", client_id="DEM")]
        (other / "records" / "all.yaml").write_text(json.dumps({"records": rules}), encoding="utf-8")
        import server
        self.http = TestClient(server.app)

    def headers(self, account):
        return {**HEADERS, "X-Account-Id": account}

    def start(self, account):
        return self.http.post(f"/api/session?account={account}", headers=HEADERS).json()

    def ask(self, sid, account, text="What is the logo rule?"):
        return self.http.post(f"/api/session/{sid}/message", json={"text": text}, headers=self.headers(account))

    def test_each_account_answers_from_its_own_rules_only(self):
        demo, other = self.start("DEM"), self.start("OTH")
        self.assertEqual((demo["account_id"], other["account_id"]), ("DEM", "OTH"))
        demo_answer = self.ask(demo["id"], "DEM").json()["messages"][-1]["text"]
        other_answer = self.ask(other["id"], "OTH").json()["messages"][-1]["text"]
        self.assertIn("DEM-BRD-3", demo_answer)
        self.assertNotIn("OTH-", demo_answer)
        self.assertIn("OTH-BRD-1", other_answer)
        self.assertNotIn("DEM-", other_answer)  # not even a stray record inside its own folder

    def test_a_conversation_is_closed_to_other_accounts(self):
        sid = self.start("DEM")["id"]
        self.assertEqual(self.ask(sid, "OTH").status_code, 409)
        self.assertEqual(self.http.get(f"/api/session/{sid}", headers=self.headers("OTH")).status_code, 409)
        no_account = {"X-Requested-With": "creative-review"}
        self.assertEqual(self.http.post(f"/api/session/{sid}/message", json={"text": "hi"},
                                        headers=no_account).status_code, 400)
        upload = self.http.post(f"/api/session/{sid}/upload", files={"file": ("a.png", png())},
                                headers=self.headers("OTH"))
        self.assertEqual(upload.status_code, 409)
        self.assertFalse((self.tmp / "data" / "other" / "uploads").exists())

    def test_ai_prompt_carries_only_the_active_account(self):
        other = self.start("OTH")
        with mock.patch.object(config, "OPENROUTER_API_KEY", "test"):
            with mock.patch.object(llm, "complete", return_value="ok") as called:
                self.ask(other["id"], "OTH", "Tell me about the logo")
        system, prompt = called.call_args[0][:2]
        self.assertIn("Other Co", system)
        self.assertIn("British English", system)
        self.assertIn("OTH-BRD-1", prompt)
        self.assertNotIn("DEM-", prompt)

    def test_account_without_rules_cannot_review(self):
        manage = load_script()
        manage.main(["add", "blank", "--id", "BLK", "--name", "Blank Co"])
        session = self.start("BLK")
        self.assertIn("No approved brand rules", session["messages"][0]["text"])
        upload = self.http.post(f"/api/session/{session['id']}/upload", files={"file": ("a.png", png())},
                                headers=self.headers("BLK"))
        self.assertEqual(upload.status_code, 409)
        listed = {a["id"]: a for a in self.http.get("/api/info").json()["accounts"]}
        self.assertEqual((listed["BLK"]["connected"], listed["DEM"]["connected"]), (False, True))
        self.assertEqual((listed["BLK"]["brand"]["colours"], listed["OTH"]["brand"]["colours"]), ([], []))
        self.assertEqual(listed["DEM"]["brand"]["colours"], ["#7A3FF2", "#10243E"])

    def test_disabled_account_disappears(self):
        sid = self.start("OTH")["id"]
        load_script().main(["disable", "other"])
        self.assertNotIn("OTH", [a["id"] for a in self.http.get("/api/info").json()["accounts"]])
        self.assertEqual(self.http.post("/api/session?account=OTH", headers=HEADERS).status_code, 404)
        self.assertEqual(self.ask(sid, "OTH").status_code, 404)

    def test_theme_keeps_only_real_colours_and_font_names(self):
        meta = self.tmp / "knowledge" / "other" / "client.yaml"
        meta.write_text('client_id: "OTH"\nname: "Other Co"\ntheme:\n  button: "#112233"\n'
                        '  sidebar: "red; } body {"\n  font_body: "Roboto"\n  radius: 900\n', encoding="utf-8")
        listed = {a["id"]: a for a in self.http.get("/api/info").json()["accounts"]}
        self.assertEqual(listed["OTH"]["theme"], {"button": "#112233", "font_body": "Roboto"})
        self.assertEqual(listed["DEM"]["theme"], {})

    def test_logo_cannot_reach_outside_its_folder(self):
        meta = self.tmp / "knowledge" / "other" / "client.yaml"
        (self.tmp / "knowledge" / "demo" / "secret.png").write_bytes(png())
        meta.write_text('client_id: "OTH"\nname: "Other Co"\nlogo: "../demo/secret.png"\n', encoding="utf-8")
        self.assertEqual(self.http.get("/api/accounts/OTH/logo").status_code, 404)


class StackTests(Base):
    def setUp(self):
        super().setUp()
        import server
        self.http = TestClient(server.app)

    def test_health_reports_stack_status(self):
        res = self.http.get("/api/health")
        self.assertEqual(res.status_code, 200)
        self.assertIn("database", res.json())
        self.assertIn("celery", res.json())
        self.assertIn("google_auth", res.json())

    def test_google_oauth_guards_api_and_accepts_signed_session(self):
        from agent import auth
        with mock.patch.object(config, "GOOGLE_CLIENT_ID", "cid"), \
                mock.patch.object(config, "GOOGLE_CLIENT_SECRET", "csec"):
            denied = self.http.get("/api/info")
            self.assertEqual(denied.status_code, 401)
            self.assertEqual(denied.json()["auth"], "google")
            login = self.http.get("/api/auth/login", follow_redirects=False)
            self.assertEqual(login.status_code, 307)
            self.assertIn("accounts.google.com", login.headers["location"])
            token = auth.sign_session({"email": "dev@trilliant.test", "name": "Dev", "picture": ""})
            self.http.cookies.set("cr_user", token)
            allowed = self.http.get("/api/info")
            self.assertEqual(allowed.status_code, 200)
            self.assertEqual(allowed.json()["auth"]["user"]["email"], "dev@trilliant.test")

    def test_celery_enqueue_used_when_broker_enabled(self):
        from agent import celery_app, chat, store
        session = store.new_session("demo", "DEM")
        with mock.patch.object(celery_app, "enabled", return_value=True), \
                mock.patch.object(celery_app, "enqueue_review") as enq:
            chat._run(session)
        enq.assert_called_once_with(session["id"])


def load_script():
    spec = importlib.util.spec_from_file_location("manage_account", Path("scripts/manage_account.py").resolve())
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


if __name__ == "__main__":
    unittest.main()
