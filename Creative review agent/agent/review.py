"""Runs every check on one creative and produces a standard scorecard and verdict."""
import time

from . import checks, intake, llm, vision
from .knowledge import CATEGORIES

TYPES = {
    "static_image": "Social post", "ad_image": "Ad", "carousel": "Carousel", "infographic": "Infographic",
    "banner": "Banner", "presentation": "Presentation", "brochure": "Brochure", "flyer": "Flyer",
    "pocketbook": "Pocket book", "tent_card": "Tent card", "standee": "Standee", "wall_design": "Wall design",
    "website_banner": "Web banner", "web_page": "Web page",
}
PLATFORMS = {"linkedin": "LinkedIn", "instagram": "Instagram", "facebook": "Facebook", "youtube": "YouTube", "website": "Website", "print": "Print",
             "event": "Event", "other": "Other"}
VERDICTS = {
    "ready": "Ready for Client Review",
    "improve": "Needs Improvements",
    "major": "Major Corrections Required",
    "incomplete": "Person Check Needed",
}
SEVERITY_ORDER = {"critical": 0, "major": 1, "minor": 2, "suggestion": 3}


def verdict(findings, ai_ran):
    live = [f for f in findings if not f["dismissed"]]
    broken = [f for f in live if f["kind"] == "violation"]
    critical = sum(f["severity"] == "critical" for f in broken)
    major = sum(f["severity"] == "major" for f in broken)
    if critical or major >= 3:
        return "major"
    if major or any(f["kind"] == "check" and f["severity"] in ("critical", "major") for f in live):
        return "improve"
    # never call a creative ready when the visual review did not happen
    return "ready" if ai_ran else "incomplete"


def scorecard(findings, covered):
    cards = []
    for key, name in CATEGORIES:
        live = [f for f in findings if f["category"] == key and not f["dismissed"]]
        if any(f["kind"] == "violation" and f["severity"] != "suggestion" for f in live):
            state = "fix"
        else:
            state = covered.get(key, "skipped")
        cards.append({"key": key, "name": name, "state": state, "count": len(live)})
    return cards


def run(kb, meta, context, progress=lambda step: None):
    folder = intake.folder_for(kb.slug, meta["id"])
    images = [folder / f"page-{i}.png" for i in range(1, len(meta["pages"]) + 1)]
    ctype, platform = context["type"], context["platform"]
    context = {**context, "type_label": TYPES[ctype], "platform_label": PLATFORMS[platform]}

    progress("Pulling the rules that apply")
    rules = kb.rules_for(ctype, platform)
    findings, texts, covered, notes, swatches = [], {}, {}, [], []

    progress("Measuring colour, size and format")
    findings += checks.check_platform(kb, meta, ctype, platform)
    covered["platform"] = "pass" if meta["ext"] not in ("pdf", "pptx") else "skipped"
    if images:
        swatches = checks.palette(kb, images)
        findings += checks.check_colour(kb, swatches)
        covered["colour"] = "part"  # palette measured; how colour is used needs eyes

    findings += checks.check_measured(kb, rules, meta, images, folder)
    found, settled = checks.check_logo(kb, rules, images)
    findings += found

    typed = 0
    if meta["ext"] not in ("pdf", "pptx"):
        progress("Measuring the type: size, contrast, hierarchy and margins")
        found, typed = checks.check_typography(kb, rules, images)
        findings += found
        if typed:
            covered["readability"] = "pass"
            covered["typography"] = "part"  # measured; the typeface itself is the AI's reading

    if meta["ext"] == "pdf":
        progress("Reading fonts and testing contrast")
        found, pages, spans = checks.check_pdf(kb, folder / "original.pdf", images)
        findings += found
        texts = {i: t for i, t in enumerate(pages, 1) if t.strip()}
        if spans:
            covered["typography"] = "pass"
            covered["readability"] = "pass"
        else:
            notes.append("This PDF has no live text (it is outlined or flattened), so fonts could not be measured.")
    elif meta["ext"] == "pptx":
        progress("Reading slide text and fonts")
        findings += checks.check_fonts_pptx(kb, meta["slides"])
        texts = {i: s["text"] for i, s in enumerate(meta["slides"], 1) if s["text"].strip()}
        covered["typography"] = "pass"
        notes.append("PowerPoint files are checked for text and fonts only. Export to PDF for a visual review.")

    ai_ran, summary, passed, read_by_ai = False, "", [], False
    imagery_present, imagery_items, people_seen = None, [], None
    if not llm.available():
        notes.append("The AI visual review is off (no OpenRouter key), so logo, layout and imagery were not checked.")
    else:
        progress("Looking at the design with AI")
        try:
            slide_text = "\n---\n".join(texts.values()) if meta["ext"] == "pptx" else None
            result = vision.review(kb, rules, images, context, slide_text)
        except llm.LLMError as exc:
            notes.append(f"The AI visual review did not run: {exc}")
        else:
            summary, passed = result["summary"], result["passed"]
            # what has been measured as correct is not reopened by the model's opinion
            findings += [f for f in result["findings"] if f["rule_id"] not in settled
                         and not ("*logo" in settled and f["category"] == "logo")
                         # a picture that is not there cannot break an imagery rule
                         and not (f["category"] == "imagery" and result["imagery_present"] is False)]
            imagery_present, imagery_items, people_seen = (
                result["imagery_present"], result["imagery_items"], result["people"])
            if images:
                ai_ran = True
                for key in ("logo", "colour", "typography", "layout", "imagery", "copy", "readability"):
                    if key == "typography" and meta["ext"] not in ("pdf", "pptx"):
                        continue  # measured, but the typeface itself cannot be read from a picture
                    covered[key] = "pass"
                # no picture is "No image", never a pass; an answer that did not say is only partly checked
                covered["imagery"] = "none" if imagery_present is False else "pass" if imagery_present else "part"
            if len(images) > vision.MAX_PAGES:
                ai_ran = False
                notes.append(f"The AI looked at the first {vision.MAX_PAGES} pages only.")
            if meta["ext"] not in ("pdf", "pptx"):
                texts, read_by_ai = result["pages_text"], True

    progress("Checking names, taglines and buttons")
    for page, text in texts.items():
        findings += checks.check_names(kb, text, page=page, engine="ai" if read_by_ai else "measured")
    # people can only be confirmed by a person, from their LinkedIn profile
    people_texts = {**texts, 0: context.get("copy") or ""} if context.get("copy") else texts
    findings += checks.check_people(kb, people_texts, people_seen)
    if context.get("copy"):
        for f in checks.check_names(kb, context["copy"]):
            f["detail"] = "In your caption: " + f["detail"]
            findings.append(f)
    if texts or context.get("copy"):
        covered["copy"] = "pass"

    progress("Writing the verdict")
    unique, seen = [], set()
    for f in findings:
        mark = (f["rule_id"], f["title"].lower(), f["page"])
        if mark not in seen:
            seen.add(mark)
            unique.append(f)
    unique.sort(key=lambda f: (SEVERITY_ORDER[f["severity"]], f["kind"] != "violation", f["page"]))
    for n, f in enumerate(unique, 1):
        f["n"] = n
    return refresh({
        "created": time.strftime("%Y-%m-%d %H:%M"),
        "file": meta["name"], "upload_id": meta["id"], "sha256": meta["sha256"],
        "pages": meta["pages"], "context": context, "findings": unique, "palette": swatches,
        "covered": covered, "ai_ran": ai_ran, "imagery_seen": imagery_items, "summary": summary, "notes": notes,
        "rules_checked": len(rules), "passed": passed,
    })


def refresh(result):
    key = verdict(result["findings"], result["ai_ran"])
    result["verdict"] = {"key": key, "label": VERDICTS[key]}
    result["scorecard"] = scorecard(result["findings"], result["covered"])
    return result


def compare(old, new):
    """What changed between two versions of a creative."""
    def mark(f):
        return (f["rule_id"] or f["title"].lower(), f["category"])

    before = {mark(f): f for f in old["findings"] if not f["dismissed"]}
    after = {mark(f): f for f in new["findings"] if not f["dismissed"]}
    return {
        "fixed": [before[k]["title"] for k in before if k not in after],
        "open": [after[k]["title"] for k in after if k in before],
        "new": [after[k]["title"] for k in after if k not in before],
    }
