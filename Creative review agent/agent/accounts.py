"""The client account registry. One folder under knowledge/clients/ is one account.

Everything about an account is read from its client.yaml on each call, so adding,
editing or disabling an account needs no code change and no restart.
"""
import re

import yaml

from . import config

SLUG = re.compile(r"[a-z0-9][a-z0-9_-]{0,40}")
LOGO_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}


_HEX = re.compile(r"#[0-9A-Fa-f]{6}")
_FONT = re.compile(r"[A-Za-z][A-Za-z0-9 ]{0,30}")
THEME_COLOURS = ("button", "button_text", "button_dark", "button_dark_text", "link", "link_dark", "highlight", "sidebar",
                 "ink", "ink_soft", "page_from", "page_to", "cta_from", "cta_to", "cta_text")


def theme(data):
    """The account's website colours and fonts. Anything not clearly a colour or a font name is dropped."""
    raw = data if isinstance(data, dict) else {}
    out = {k: raw[k] for k in THEME_COLOURS if _HEX.fullmatch(str(raw.get(k, "")))}
    out.update({k: raw[k] for k in ("font_body", "font_heading") if _FONT.fullmatch(str(raw.get(k, "")))})
    if isinstance(raw.get("radius"), int) and 0 <= raw["radius"] <= 40:
        out["radius"] = raw["radius"]
    return out


def read_yaml(path):
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def inside(folder, relative):
    """The file at `relative` inside one account folder, or None. Never reaches another account."""
    path = (folder / str(relative)).resolve()
    return path if path.is_file() and path.is_relative_to(folder.resolve()) else None


def _account(folder):
    data = read_yaml(folder / "client.yaml")
    instructions = data.get("instructions") or ""
    if isinstance(instructions, list):
        instructions = "\n".join(f"- {line}" for line in instructions)
    logo = data.get("logo") and inside(folder, data["logo"])
    return {
        "id": str(data.get("client_id") or folder.name),
        "slug": folder.name,
        "name": str(data.get("name") or folder.name),
        "enabled": data.get("status", "active") == "active",
        "website": data.get("website") or "",
        "instructions": str(instructions).strip()[:4000],
        "logo_path": logo if logo and logo.suffix.lower() in LOGO_TYPES else None,
        "logo_backdrop": data.get("logo_backdrop") or "",
        "theme": theme(data.get("theme")),
    }


def list_accounts(include_disabled=False):
    out, taken = [], set()
    if config.KNOWLEDGE_DIR.is_dir():
        for folder in sorted(config.KNOWLEDGE_DIR.iterdir()):
            if not (SLUG.fullmatch(folder.name) and (folder / "client.yaml").is_file()):
                continue
            try:
                account = _account(folder)
            except (yaml.YAMLError, AttributeError, OSError) as exc:
                print(f"Account '{folder.name}' skipped: client.yaml could not be read ({type(exc).__name__}).")
                continue
            if account["id"] in taken:
                print(f"Account '{folder.name}' skipped: client_id {account['id']} is already used.")
                continue
            taken.add(account["id"])
            if account["enabled"] or include_disabled:
                out.append(account)
    return out


def get(account_id):
    """An enabled account by its ID, or None."""
    return next((a for a in list_accounts() if a["id"] == account_id), None)


def by_slug(slug):
    return next((a for a in list_accounts() if a["slug"] == slug), None)
