"""Loads ONE client's knowledge folder and picks the rules that apply to a creative."""
import re
import time

import yaml

from . import accounts, config
from .accounts import read_yaml as _read

LABELS = {
    "team_rule": "Team rule",
    "official_brand_rule": "Guideline violation",
    "client_feedback": "Client feedback",
    "official_website": "Differs from website",
    "pending_verification": "Needs verification",
    "internal_discussion": "Team note",
    "external_advice": "Recommendation",
}
AUTHORITATIVE = ("team_rule", "official_brand_rule", "client_feedback")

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
    "ad_specs": "platform", "social_size": "platform",
}


class Knowledge:
    def __init__(self, slug):
        self.account = accounts.by_slug(slug)
        if not self.account:
            raise ValueError("Unknown client workspace.")
        self.slug = slug
        self.folder = config.KNOWLEDGE_DIR / slug
        self.records = []
        for path in sorted((self.folder / "records").glob("*.yaml")):
            data = _read(path)
            defaults = data.get("defaults", {})
            for raw in data.get("records", []):
                rec = {**defaults, **raw}
                if rec.get("client_id", self.account["id"]) != self.account["id"]:
                    print(f"Record {rec.get('id')} in '{slug}' belongs to another account and was ignored.")
                    continue
                if rec.get("active", True):
                    self.records.append(rec)
        self._apply_edits()
        self._drop_removed_examples()
        self.by_id = {r["id"]: r for r in self.records}
        sources = _read(self.folder / "sources.yaml") if (self.folder / "sources.yaml").is_file() else {}
        self.sources = {s["id"]: s for s in sources.get("sources", []) if isinstance(s, dict)}
        questions = self.folder / "open-questions.yaml"
        self.questions = (_read(questions).get("questions", []) if questions.is_file() else [])

    def _edits(self):
        path = self.folder / "edits.yaml"
        data = (_read(path) if path.is_file() else {}) or {}
        return {"changed": data.get("changed") or {}, "added": data.get("added") or [],
                "removed_examples": data.get("removed_examples") or [],
                "accepted_words": data.get("accepted_words") or []}

    def _write_edits(self, edits):
        temp = self.folder / "edits.yaml.tmp"
        temp.write_text("# Rules changed or added, and examples removed, in the app.\n"
                        + yaml.safe_dump(edits, allow_unicode=True, sort_keys=False), encoding="utf-8")
        temp.replace(self.folder / "edits.yaml")

    def accepted_words(self):
        """Words the team has been asked about and said to keep."""
        return self._edits()["accepted_words"]

    def accept_word(self, word):
        edits = self._edits()
        if word not in edits["accepted_words"]:
            edits["accepted_words"].append(word)
            self._write_edits(edits)

    def _apply_edits(self):
        """Wording the team changed or added in the app, kept apart from the source records."""
        edits = self._edits()
        for rec in self.records:
            if rec["id"] in edits["changed"]:
                rec["wording"] = edits["changed"][rec["id"]]["wording"]
        for rec in edits["added"]:
            if rec.get("client_id") == self.account["id"]:
                self.records.append(dict(rec))

    def save_edits(self, changed, added):
        """changed: {rule id: new text}. added: [(title, text)]. Raises ValueError if anything is not valid."""
        edits, now = self._edits(), time.strftime("%Y-%m-%d %H:%M")
        for rule_id, text in changed.items():
            rec, text = self.by_id.get(rule_id), text.strip()
            if not rec or not 0 < len(text) <= 2000:
                raise ValueError("Each rule needs some text, up to 2000 characters.")
            new = [line.strip() for line in text.splitlines() if line.strip()] \
                if isinstance(rec.get("wording"), list) else text
            if new == rec.get("wording"):
                continue
            history = edits["changed"].get(rule_id, {}).get("previous", [])
            edits["changed"][rule_id] = {"wording": new, "updated": now,
                                         "previous": history + [{"wording": rec.get("wording"), "until": now}]}
        for title, text in added:
            title, text = title.strip(), text.strip()
            if not 0 < len(title) <= 120 or not 0 < len(text) <= 2000:
                raise ValueError("A new rule needs a short title and its text.")
            edits["added"].append({
                "id": f"{self.account['id']}-USER-{len(edits['added']) + 1:03d}", "client_id": self.account["id"],
                "title": title, "wording": text, "category": "team_rules", "subcategory": "layout",
                "authority": "team_rule", "approval_status": "approved", "severity": "major",
                "creative_types": ["all"], "platforms": ["all"],
                "sources": [{"doc": f"Added in the app, {now}"}]})
        self._write_edits(edits)

    @property
    def connected(self):
        """True once the account has at least one approved rule to judge a creative against."""
        return any(r.get("authority") in AUTHORITATIVE and r.get("approval_status") != "pending"
                   for r in self.records)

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
    def person_photo(self, person_id):
        """The profile photo kept for one listed person of this account, or None."""
        rec = self.by_id.get(person_id)
        if not rec or rec.get("check") != "person":
            return None
        path = self.folder / "people-photos" / f"{rec['id']}.jpg"
        return path if path.is_file() else None

    def feedback_for(self, finding):
        """The client's own feedback behind a finding, so the designer sees it was the client who asked."""
        rec = self.by_id.get(finding["rule_id"])
        if not rec:
            return []
        if rec.get("authority") == "client_feedback":
            ids = [rec["id"]]
        else:
            path = self.folder / "feedback-links.yaml"
            ids = ((_read(path) or {}) if path.is_file() else {}).get(rec["id"], [])
        # "the logo must be prominent" says nothing about which logo version or colour to use
        if finding["category"] == "logo" and re.match(r"(Wrong logo|The logo lettering)", finding["title"]):
            ids = []
        return [{"title": r.get("title"), "wording": self.wording(r)} for r in map(self.by_id.get, ids)
                if r and r.get("authority") == "client_feedback"]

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

    def _drop_removed_examples(self):
        """A rule that says to follow a particular design goes with it when that design is removed."""
        removed = set(self._edits()["removed_examples"])
        path = self.folder / "references.yaml"
        if not removed or not path.is_file():
            return
        files = {a.get("file") for a in (_read(path) or {}).get("assets", []) if a.get("id") in removed}
        self.records = [r for r in self.records if not files & set(r.get("reference_files") or [])]

    def remove_example(self, asset_id):
        """Takes an example out of use. The file and its entry in references.yaml stay."""
        if asset_id not in {e["id"] for e in self.examples()}:
            return False
        edits = self._edits()
        edits["removed_examples"].append(asset_id)
        self._write_edits(edits)
        return True

    def restore_examples(self):
        edits = self._edits()
        edits["removed_examples"] = []
        self._write_edits(edits)

    def removed_examples(self):
        return len(self._edits()["removed_examples"])

    def examples(self):
        """Approved and not-allowed designs, newest first. Screenshots of web pages are not designs."""
        path = self.folder / "references.yaml"
        assets = ((_read(path) or {}).get("assets", []) if path.is_file() else [])
        out, removed = [], set(self._edits()["removed_examples"])
        for a in assets:
            file = accounts.inside(self.folder, a.get("file", ""))
            good = a.get("approval_status") == "approved" and a.get("verdict") in (
                "approved_example", "good_example", "theme_to_follow")
            bad = a.get("verdict") == "bad_example"
            if file and a.get("id") not in removed and a.get("creative_type") != "website" and (good or bad):
                out.append({"id": a["id"], "title": a.get("title", ""), "type": a.get("creative_type", ""),
                            "kind": "Not allowed" if bad else "Theme to follow" if a["verdict"] == "theme_to_follow"
                            else "Approved", "reason": a.get("reason_stated", ""),
                            "confidential": bool(a.get("confidential")), "path": file})
        return out[::-1]

    def logo_images(self):
        """(rule title, path) for logo artwork cited by logo rules."""
        seen, out = set(), []
        for r in self.records:
            if r.get("subcategory") != "logo":
                continue
            for s in r.get("sources", []):
                for name in (s.get("files", []) if isinstance(s, dict) else []):
                    path = accounts.inside(self.folder, f"sources/logos/{name}")
                    if name not in seen and path:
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
