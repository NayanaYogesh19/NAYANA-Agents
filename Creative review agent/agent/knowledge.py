"""Loads ONE client's knowledge folder and picks the rules that apply to a creative."""
import re

import yaml

from . import config

LABELS = {
    "official_brand_rule": "Guideline violation",
    "client_feedback": "Client feedback",
    "official_website": "Differs from website",
    "pending_verification": "Needs verification",
    "internal_discussion": "Team note",
    "external_advice": "Recommendation",
}
AUTHORITATIVE = ("official_brand_rule", "client_feedback")

CATEGORIES = [
    ("logo", "Logo"),
    ("colour", "Colour"),
    ("typography", "Typography"),
    ("layout", "Layout"),
    ("imagery", "Imagery"),
    ("copy", "Text & names"),
    ("readability", "Readability"),
    ("platform", "Platform fit"),
]
_CATEGORY_BY_SUB = {
    "logo": "logo", "logo_element": "logo",
    "colour": "colour", "colour_direction": "colour", "background": "colour",
    "typography": "typography",
    "imagery": "imagery", "icons": "imagery", "illustration": "imagery", "graphics": "imagery",
    "voice": "copy", "positioning": "copy", "product_name": "copy", "service": "copy",
    "solution": "copy", "refates": "copy", "use_case": "copy", "industry": "copy",
    "cta": "copy", "tagline": "copy", "service_name": "copy", "menu_names": "copy",
    "accessibility": "readability",
    "ad_specs": "platform",
}


def _read(path):
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def list_clients():
    out = []
    if config.KNOWLEDGE_DIR.is_dir():
        for folder in sorted(config.KNOWLEDGE_DIR.iterdir()):
            meta = folder / "client.yaml"
            if meta.is_file():
                data = _read(meta)
                if data.get("status", "active") == "active":
                    out.append({"slug": folder.name, "id": data.get("client_id"), "name": data.get("name", folder.name)})
    return out


class Knowledge:
    def __init__(self, slug):
        if slug not in {c["slug"] for c in list_clients()}:
            raise ValueError("Unknown client workspace.")
        self.slug = slug
        self.folder = config.KNOWLEDGE_DIR / slug
        self.records = []
        for path in sorted((self.folder / "records").glob("*.yaml")):
            data = _read(path)
            defaults = data.get("defaults", {})
            for raw in data.get("records", []):
                rec = {**defaults, **raw}
                if rec.get("active", True):
                    self.records.append(rec)
        self.by_id = {r["id"]: r for r in self.records}
        sources = _read(self.folder / "sources.yaml") if (self.folder / "sources.yaml").is_file() else {}
        self.sources = {s["id"]: s for s in sources.get("sources", []) if isinstance(s, dict)}
        questions = self.folder / "open-questions.yaml"
        self.questions = (_read(questions).get("questions", []) if questions.is_file() else [])

    # ---- selection -------------------------------------------------------
    def rules_for(self, creative_type, platform):
        picked = []
        for r in self.records:
            types = r.get("creative_types") or ["all"]
            platforms = r.get("platforms") or ["all"]
            if "all" not in types and creative_type not in types:
                continue
            if "all" not in platforms and platform not in platforms:
                continue
            if r.get("category") == "competitor_reference":
                continue  # competitor notes are never used to judge a creative
            if r.get("authority") == "pending_verification" and r.get("related"):
                continue  # reported under the related record instead
            picked.append(r)
        return picked

    # ---- describing a rule ----------------------------------------------
    def category(self, rec):
        return _CATEGORY_BY_SUB.get(rec.get("subcategory"), "layout")

    def severity(self, rec):
        """Only approved client and brand records may be more than a suggestion."""
        if rec.get("authority") not in AUTHORITATIVE or rec.get("approval_status") == "pending":
            return "suggestion"
        return rec.get("severity", "suggestion")

    def label(self, rec):
        if rec.get("approval_status") == "pending" and rec.get("authority") in AUTHORITATIVE:
            return "Needs verification"
        return LABELS.get(rec.get("authority"), "Recommendation")

    @staticmethod
    def wording(rec):
        w = rec.get("wording", "")
        return "; ".join(str(x) for x in w) if isinstance(w, list) else str(w)

    def source_text(self, rec):
        parts = []
        for s in rec.get("sources", []):
            if not isinstance(s, dict):
                parts.append(str(s))
                continue
            doc = self.sources.get(s.get("doc"), {})
            text = doc.get("title") or s.get("url") or s.get("doc", "")
            if s.get("page"):
                text += f", page {s['page']}"
            if s.get("line"):
                text += f", line {s['line']}"
            if s.get("section"):
                text += f", section {s['section']}"
            parts.append(text)
        return "; ".join(parts)

    def questions_for(self, rule_id):
        return [q["question"] for q in self.questions
                if q.get("status") == "open" and rule_id in (q.get("affects") or [])]

    # ---- brand facts used by the measured checks -------------------------
    def brand_colours(self):
        found = {}
        for r in self.records:
            if r.get("authority") in AUTHORITATIVE and r.get("subcategory") == "colour":
                for hexcode in re.findall(r"#[0-9A-Fa-f]{6}", self.wording(r)):
                    found.setdefault(hexcode.upper(), r["id"])
        return found

    def font_families(self):
        families, rule = set(), None
        for r in self.records:
            if r.get("subcategory") != "typography" or r.get("authority") != "official_brand_rule":
                continue
            lines = r["wording"] if isinstance(r.get("wording"), list) else []
            for line in lines:
                m = re.match(r"^([A-Z][A-Za-z]+)\s+(?:Bold|Regular|Medium|SemiBold|Light|for)\b", str(line))
                if m:
                    families.add(m.group(1))
                    rule = rule or r
        return families, rule

    def name_rules(self):
        return [r for r in self.records if r.get("category") == "naming_dictionary" or r.get("match")]

    def logo_images(self):
        """(rule title, path) for logo artwork cited by logo rules."""
        seen, out = set(), []
        for r in self.records:
            if r.get("subcategory") != "logo":
                continue
            for s in r.get("sources", []):
                for name in (s.get("files", []) if isinstance(s, dict) else []):
                    path = self.folder / "sources" / "logos" / name
                    if name not in seen and path.is_file():
                        seen.add(name)
                        out.append((r["title"], path))
        return out

    def search(self, text, limit=4):
        stop = {"the", "and", "for", "what", "rule", "rules", "about", "are", "can", "how", "should", "use", "our",
                "show", "tell", "with", "does", "which"}
        words = set()
        for w in re.findall(r"[a-z]{3,}", text.lower()):
            if w in stop:
                continue
            w = w.replace("color", "colour")
            words.add(w[:-1] if w.endswith("s") and len(w) > 3 else w)
        scored = []
        for r in self.records:
            if r.get("category") == "competitor_reference":
                continue
            head = f"{r.get('title', '')} {r.get('subcategory', '')}".lower()
            body = self.wording(r).lower()
            score = sum(3 for w in words if w in head) + sum(1 for w in words if w in body)
            if score:
                scored.append((score, r.get("authority") in AUTHORITATIVE, r["id"], r))
        scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
        return [t[3] for t in scored[:limit]]
