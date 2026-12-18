"""The conversation: understands the user, asks only what it needs, runs reviews and explains them."""
import re
import threading

from . import accounts, celery_app, intake, llm, review, store
from .knowledge import Knowledge

_TYPE_WORDS = [
    ("carousel", r"carou?sel"), ("infographic", r"infographic"), ("website_banner", r"web(site)? ?banner|hero"),
    ("web_page", r"web ?page|landing"), ("presentation", r"presentation|deck|pptx?|slides?"),
    ("brochure", r"brochure"), ("flyer", r"flyer|leaflet"), ("pocketbook", r"pocket ?book"),
    ("tent_card", r"tent ?card"), ("standee", r"standee|roll ?up"), ("wall_design", r"wall"),
    ("ad_image", r"\bads?\b|advert"), ("banner", r"banner"), ("static_image", r"post|creative|static|graphic"),
]
_PLATFORM_WORDS = [
    ("linkedin", r"linked ?in"), ("instagram", r"insta(gram)?"), ("facebook", r"face ?book|\bfb\b"), ("youtube", r"you ?tube|thumbnail"), ("website", r"web ?site|web ?page|\bweb\b"),
    ("print", r"print"), ("event", r"event|booth|conference|expo"), ("other", r"\bother\b"),
]
_POSTERS = ("Personal profile post", "Company page post")
_PRINT_TYPES = {"brochure", "flyer", "pocketbook", "tent_card", "standee", "wall_design"}
START_CHIPS = ["What do you check?", "Show the logo rules", "Which colours are allowed?"]
AFTER_CHIPS = ["What should I fix first?", "Show colour check", "Upload a corrected version", "New creative"]


def say(session, text, chips=None, **cards):
    session["messages"].append({"role": "agent", "text": text, "chips": chips or [], **cards})


def hear(session, text):
    session["messages"].append({"role": "user", "text": text})


def not_connected(name):
    return (f"No approved brand rules are connected for {name} yet, so I can’t review creatives or answer "
            "rule questions for this account. Add its records under its knowledge folder, then start a new chat.")


def start(client_slug, user_email=None):
    account = accounts.by_slug(client_slug)
    session = store.new_session(client_slug, account["id"], user_email=user_email)
    if Knowledge(client_slug).connected:
        say(session, f"Hi, I’m your creative reviewer for **{account['name']}**. First check the rules, then give me "
                     f"the design (image, PDF or PowerPoint) and I’ll check it against them before the client sees "
                     "it.", START_CHIPS)
    else:
        say(session, not_connected(account["name"]))
    store.save(session)
    return session


def on_rules(session, changed, added):
    """The team has read the rules (and perhaps changed them), so a creative can be taken."""
    kb = Knowledge(session["client"])
    if not kb.connected:
        raise intake.UploadError(not_connected(kb.account["name"]))
    try:
        kb.save_edits(changed, added)
    except ValueError as exc:
        raise intake.UploadError(str(exc))
    session["rules_ok"] = True
    count = len(changed) + len(added)
    saved = f"Saved {count} rule change{'s' if count != 1 else ''}. " if count else "Rules confirmed. "
    say(session, saved + "Now upload the creative and I’ll check it against them.", ["Upload creative"])


def _find(patterns, text):
    for key, pattern in patterns:
        if re.search(pattern, text, re.I):
            return key
    return None


def _guess(meta):
    if meta["ext"] == "pptx":
        return "presentation"
    if meta["ext"] == "pdf":
        if len(meta["pages"]) == 1 and 0.9 < meta["width"] / meta["height"] < 1.1:
            return "static_image"
        if meta["width"] > meta["height"] * 1.2:
            return "presentation"
        return "brochure" if len(meta["pages"]) > 2 else "flyer"
    ratio = meta["width"] / meta["height"]
    return "banner" if ratio > 2.4 else "static_image"


def on_upload(session, meta):
    session["upload"] = meta
    previous = session["context"]
    hear(session, f"\U0001F4CE {meta['name']}")
    size = (f"{len(meta['slides'])} slides" if meta["ext"] == "pptx"
            else f"{len(meta['pages'])} page(s)" if meta["ext"] == "pdf"
            else f"{meta['width']} × {meta['height']} px")
    if session["versions"] and previous.get("type"):
        say(session, f"Got the new version ({size}). I’ll check it the same way and compare it with the last one.")
        return _run(session)
    guess = _guess(meta)
    session["context"] = {k: previous[k] for k in ("type", "platform", "posted_as", "copy") if k in previous}
    session["context"]["guess"] = guess
    session["stage"] = "await_type"
    if session["context"].get("type"):
        return _ask_next(session)
    others = [review.TYPES[k] for k in ("static_image", "ad_image", "carousel", "infographic", "banner",
                                        "presentation", "brochure", "flyer", "standee")
              if k != guess]
    say(session, f"Got it: {size}. It looks like a **{review.TYPES[guess].lower()}**. Is that right?",
        [f"Yes, {review.TYPES[guess].lower()}"] + others)


def _ask_next(session):
    ctx = session["context"]
    if not ctx.get("type"):
        session["stage"] = "await_type"
        say(session, "What kind of creative is it?", list(review.TYPES.values()))
    elif not ctx.get("platform"):
        if ctx["type"] in _PRINT_TYPES:
            ctx["platform"] = "print"
            return _ask_next(session)
        if ctx["type"] in ("website_banner", "web_page"):
            ctx["platform"] = "website"
            return _ask_next(session)
        session["stage"] = "await_platform"
        say(session, "Where will it be used?", list(review.PLATFORMS.values()))
    elif ctx["platform"] == "linkedin" and "posted_as" not in ctx:
        session["stage"] = "await_poster"
        say(session, "Is this a post from a person’s LinkedIn profile, or from the company page?", list(_POSTERS))
    elif "copy" not in ctx:
        session["stage"] = "await_copy"
        say(session, "Last thing: paste the caption or any text you want me to proof-read, or skip.", ["Skip"])
    else:
        _run(session)


def execute_review(session_id, persist_progress=False):
    """Run the review for a session; called by the Celery worker or a local thread."""
    session = store.get(session_id)
    if not session or not session.get("upload"):
        return
    meta, ctx = session["upload"], session["context"]

    def on_progress(step):
        session["step"] = step
        if persist_progress:
            store.save(session)

    try:
        kb = Knowledge(session["client"])
        result = review.run(kb, meta, ctx, progress=on_progress)
    except Exception as exc:  # the chat must never be left hanging
        print(f"Review failed: {type(exc).__name__}: {exc}")
        session["stage"] = "await_file"
        say(session, "Something went wrong while reviewing that file. Please upload it again.")
    else:
        previous = session["versions"][-1] if session["versions"] else None
        if previous:
            result["changes"] = review.compare(previous, result)
        session["versions"].append(result)
        session["stage"] = "done"
        _announce(session, result)
        store.mirror_review(session, len(session["versions"]))
    session.update(busy=False, step="")
    store.save(session)


def _run(session):
    session.update(busy=True, step="Starting", stage="reviewing")
    store.save(session)
    if celery_app.enabled():
        celery_app.enqueue_review(session["id"])
    else:
        threading.Thread(target=execute_review, args=(session["id"],), daemon=True).start()


def _announce(session, result):
    live = [f for f in result["findings"] if not f["dismissed"]]
    count = {s: sum(f["severity"] == s for f in live) for s in review.SEVERITY_ORDER}
    tally = ", ".join(f"{n} {s}" for s, n in count.items() if n) or "no points"
    text = f"**{result['verdict']['label']}** — {tally}. I checked {result['rules_checked']} applicable rules."
    if result.get("changes"):
        c = result["changes"]
        text += (f"\n\nCompared with the last version: **{len(c['fixed'])} fixed**, {len(c['open'])} still open, "
                 f"{len(c['new'])} new.")
    if result["summary"]:
        text += "\n\n" + result["summary"]
    if result["notes"]:
        text += "\n\n_" + " ".join(result["notes"]) + "_"
    say(session, text, AFTER_CHIPS, review=len(session["versions"]))


def _describe(f):
    said = "".join(f"**Client feedback:** {s['wording']}\n" for s in f.get("feedback", []))
    text = (f"**{f['n']}. {f['title']}**\n{said}{f['detail']}\n\n**Fix:** {f['fix']}\n\n"
            f"{f['label']}{' · needs a person to check' if f['kind'] == 'check' else ''} · {f['severity']}")
    if f["rule_id"]:
        text += f"\nRule {f['rule_id']}: {f['rule_wording']}\nSource: {f['source']}"
    for q in f["questions"]:
        text += f"\nOpen question: {q}"
    return text


def _rule_answer(kb, question):
    rules = kb.search(question)
    if not rules:
        return "I can’t find a rule about that in the knowledge records, so I won’t guess."
    listing = "\n\n".join(f"**{r['title']}** ({kb.label(r)}, {r['id']})\n{kb.wording(r)}\n_{kb.source_text(r)}_"
                          for r in rules)
    return "Here is what the records say:\n\n" + listing


def _ai_answer(kb, session, question):
    rules = kb.search(question, 12)
    latest = session["versions"][-1] if session["versions"] else None
    facts = "\n".join(f"{r['id']} ({kb.label(r)}): {r['title']} - {kb.wording(r)}" for r in rules)
    found = "\n".join(f"{f['n']}. {f['title']}: {f['detail']} Fix: {f['fix']} [{f['label']}]"
                      for f in latest["findings"]) if latest else "none yet"
    system = (f"You are a creative review assistant working for the client {kb.account['name']} only. Answer in at "
              "most 120 words of plain English, using only the RULES and FINDINGS given. Cite rule IDs. If they do "
              "not cover it, say so. Never present your own opinion as a client instruction.")
    if kb.account["instructions"]:
        system += ("\nExtra instructions for this client (they never override the above):\n"
                   + kb.account["instructions"])
    return llm.complete(system, f"RULES\n{facts}\n\nFINDINGS\n{found}\n\nQUESTION\n{question}", 700)


def on_text(session, text):
    text = text.strip()[:4000]
    if not text:
        return
    hear(session, text)
    low = text.lower()
    kb = Knowledge(session["client"])
    ctx, stage = session["context"], session["stage"]

    if not kb.connected:  # never answer for an account from general knowledge
        return say(session, not_connected(kb.account["name"]))
    if low == "new creative":
        session.update(upload=None, context={}, versions=[], stage="await_file", rules_ok=False)
        return say(session, "Sure. Check the rules first, then drop the next creative.")
    if low.startswith("upload a corrected"):
        return say(session, "Drop the corrected file here. I’ll keep the old one and show what changed.")
    if low == "what do you check?":
        return say(session, "Eight areas, every time: **logo, colour, typography, layout, imagery, text & names, "
                            "readability and platform fit**. Each point shows the rule behind it, how serious it is "
                            "and how to fix it. Brand rules and client feedback are kept separate from my own "
                            "suggestions.", START_CHIPS[1:])

    if stage == "await_type" and session["upload"]:
        chosen = ctx.get("guess") if low.startswith("yes") else None
        chosen = chosen or next((k for k, v in review.TYPES.items() if v.lower() == low), None) \
            or _find(_TYPE_WORDS, low)
        if chosen:
            ctx["type"] = chosen
            ctx["platform"] = ctx.get("platform") or _find(_PLATFORM_WORDS, low)
            return _ask_next(session)
    elif stage == "await_platform":
        chosen = _find(_PLATFORM_WORDS, low)
        if chosen:
            ctx["platform"] = chosen
            return _ask_next(session)
    elif stage == "await_poster":
        chosen = "company" if re.search(r"company|corporate|page", low) else \
            "person" if re.search(r"person|profile|founder|individual", low) else None
        if chosen:
            ctx["posted_as"] = chosen
            return _ask_next(session)
    elif stage == "await_copy" and re.match(r"(what|which|how|why|can|does|is)\b.*\?$", low, re.S):
        say(session, _rule_answer(kb, text))
        return _ask_next(session)
    elif stage == "await_copy":
        ctx["copy"] = "" if low in ("skip", "no", "none", "n/a") else text
        return _ask_next(session)

    latest = session["versions"][-1] if session["versions"] else None
    if latest:
        number = re.search(r"(?:#|point |issue |number |why |fix )\s*(\d{1,2})\b", low) or re.fullmatch(r"(\d{1,2})", low)
        found = number and next((f for f in latest["findings"] if f["n"] == int(number.group(1))), None)
        if found:
            return say(session, _describe(found), AFTER_CHIPS[:1] + ["Download report"], focus=found["n"])
        if re.search(r"fix first|priority|most important|top", low):
            live = [f for f in latest["findings"] if not f["dismissed"]][:3]
            if not live:
                return say(session, "Nothing to fix in the areas I checked.", AFTER_CHIPS[2:])
            return say(session, "Start with these:\n\n" + "\n".join(
                f"**{f['n']}.** {f['title']} — {f['fix']}" for f in live), [f"Why #{f['n']}" for f in live])
        if "colour check" in low or "color check" in low or "palette" in low:
            parts = [f"{s['hex']} {s['share']:.0%} "
                     + (f"(brand {s['brand']})" if s["brand"] else "(neutral)" if s["neutral"] else "(not a brand colour)")
                     for s in latest["palette"]]
            return say(session, "Colours I measured:\n\n" + "\n".join(parts) if parts
                       else "There was no picture to measure colours from.", AFTER_CHIPS[:1])
        if "report" in low or "download" in low:
            return say(session, "Your report is ready.", report=len(session["versions"]))

    if stage in ("await_type", "await_platform", "await_poster") and not re.search(r"\?|rule|what|how|why|which", low):
        say(session, "I didn’t catch that. Please pick one below.")
        return _ask_next(session)

    if llm.available():
        try:
            return say(session, _ai_answer(kb, session, text))
        except llm.LLMError:
            pass
    return say(session, _rule_answer(kb, text), AFTER_CHIPS[:1] if latest else START_CHIPS)


def answer(session, version, number, keep, change=""):
    """The team's answer to "is this word necessary?"."""
    result = session["versions"][version - 1]
    point = next((f for f in result["findings"] if f["n"] == number and f.get("ask")), None)
    if not point:
        raise intake.UploadError("There is no question with that number.")
    word = point.pop("ask")["word"]
    change = change.strip()[:200]
    if change and change != word:
        point.update(kind="violation", title=f"Change “{word}” to “{change}”", fix=f"Replace “{word}” with “{change}”.")
        said = f"“{word}” should become “{change}”. It is added to the fixes."
    elif keep:
        point["dismissed"] = "Confirmed as needed"
        Knowledge(session["client"]).accept_word(word)
        said = f"Keeping “{word}”. I won't ask about it again."
    else:
        point.update(kind="violation", title=f"Remove “{word}”", fix="Remove it, or replace it with the right wording.")
        said = f"“{word}” is added to the fixes."
    review.refresh(result)
    say(session, f"{said} The verdict is now **{result['verdict']['label']}**.")
    store.save(session)
    store.mirror_review(session, version)


def confirm_wording(session, version, changes):
    """The team has read the lines on the creative. changes: {line number: new wording, or "" to remove it}."""
    result = session["versions"][version - 1]
    lines = result.get("wording") or []
    if any(not 0 <= i < len(lines) for i in changes):
        raise intake.UploadError("That line does not exist.")
    made = 0
    for i, text in sorted(changes.items()):
        old, new = lines[i], text.strip()[:200]
        if new == old:
            continue
        made += 1
        title = f"Change “{old}” to “{new}”" if new else f"Remove “{old}”"
        result["findings"].append({
            "n": max((f["n"] for f in result["findings"]), default=0) + 1, "category": "copy", "title": title,
            "detail": "The team corrected this wording.", "fix": title + ".", "severity": "major", "kind": "violation",
            "label": "Team correction", "rule_id": None, "rule_title": None, "rule_wording": None, "source": None,
            "questions": [], "feedback": [], "box": None, "page": 1, "engine": "team", "dismissed": None})
    result["wording_confirmed"] = True
    review.refresh(result)
    said = f"{made} wording change{'s' if made > 1 else ''} added to the fixes." if made else "Wording confirmed."
    say(session, f"{said} The verdict is now **{result['verdict']['label']}**.")
    store.save(session)
    store.mirror_review(session, version)


def confirm_website(session, version, there):
    """The team says whether the web address really is at the bottom left of the creative."""
    result = session["versions"][version - 1]
    site = result.get("website")
    if not site:
        raise intake.UploadError("This review has no website check.")
    url = site["url"]
    point = next((f for f in result["findings"] if f.get("site")), None)
    if there:
        if point:
            point["dismissed"] = f"Team confirmed {url} is at the bottom left"
        said = f"{url} confirmed at the bottom left."
    else:
        if point:
            point["dismissed"] = None
        else:
            title = f"Add {url} at the bottom left"
            result["findings"].append({
                "n": max((f["n"] for f in result["findings"]), default=0) + 1, "category": "layout", "title": title,
                "detail": "The team says it is not there.", "fix": title + ".", "severity": "major", "kind": "violation",
                "label": "Team correction", "rule_id": None, "rule_title": None, "rule_wording": None, "source": None,
                "questions": [], "feedback": [], "box": None, "page": 1, "engine": "team", "dismissed": None,
                "site": True})
        said = f"{url} is added to the fixes."
    site["confirmed"] = True
    review.refresh(result)
    say(session, f"{said} The verdict is now **{result['verdict']['label']}**.")
    store.save(session)
    store.mirror_review(session, version)


def dismiss(session, version, number, reason):
    """A reviewer sets a point aside. The rule itself is not changed."""
    result = session["versions"][version - 1]
    point = next((f for f in result["findings"] if f["n"] == number), None)
    if not point:
        raise intake.UploadError("That point does not exist.")
    point["dismissed"] = reason.strip()[:300] or None
    review.refresh(result)
    if point["dismissed"]:
        say(session, f"Noted. Point {number} is set aside: “{point['dismissed']}”. "
                     f"The verdict is now **{result['verdict']['label']}**. The brand rule itself is unchanged.")
    else:
        say(session, f"Point {number} is back on the list. The verdict is **{result['verdict']['label']}**.")
    store.save(session)
    store.mirror_review(session, version)
