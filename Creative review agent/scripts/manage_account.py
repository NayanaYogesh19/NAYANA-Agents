"""Add, edit, enable or disable client accounts.

    python scripts/manage_account.py list
    python scripts/manage_account.py add <folder> --id ABC --name "Client name" [--website URL] [--logo file.png]
    python scripts/manage_account.py update <folder> [--name ...] [--website ...] [--logo ...]
                                              [--instructions "..."]
    python scripts/manage_account.py disable <folder>
    python scripts/manage_account.py enable <folder>

The app picks changes up on the next page load. Rules go in knowledge/clients/<folder>/records/.
"""
import argparse
import shutil
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent import accounts, config  # noqa: E402
from agent.knowledge import Knowledge  # noqa: E402


def write(path, data):
    old = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    header = "".join(f"{line}\n" for line in old[:next((i for i, t in enumerate(old) if not t.startswith("#")), 0)])
    path.write_text(header + yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["list", "add", "update", "enable", "disable"])
    parser.add_argument("folder", nargs="?")
    for name in ("id", "name", "website", "logo", "instructions"):
        parser.add_argument(f"--{name}")
    args = parser.parse_args(argv)

    if args.action == "list":
        for a in accounts.list_accounts(include_disabled=True):
            state = "disabled" if not a["enabled"] else "ready" if Knowledge(a["slug"]).connected else "no rules yet"
            print(f"{a['id']:8} {a['slug']:16} {a['name']:28} {state}")
        return
    if not args.folder or not accounts.SLUG.fullmatch(args.folder):
        sys.exit("Give a folder name using lower-case letters, numbers, - or _.")
    folder = config.KNOWLEDGE_DIR / args.folder
    meta = folder / "client.yaml"

    if args.action == "add":
        if meta.exists():
            sys.exit(f"'{args.folder}' already exists. Use update.")
        if not (args.id and args.name):
            sys.exit("add needs --id and --name.")
        if any(a["id"] == args.id for a in accounts.list_accounts(include_disabled=True)):
            sys.exit(f"The ID {args.id} is already used.")
        (folder / "records").mkdir(parents=True, exist_ok=True)
        data = {"client_id": args.id, "name": args.name, "status": "active"}
    else:
        if not meta.is_file():
            sys.exit(f"No account folder called '{args.folder}'.")
        if args.id:
            sys.exit("An account ID cannot be changed: records and conversations refer to it.")
        data = accounts.read_yaml(meta)

    for name in ("name", "website", "instructions"):
        value = getattr(args, name)
        if value is not None:
            data[name] = value
    if args.logo:
        source = Path(args.logo)
        if source.suffix.lower() not in accounts.LOGO_TYPES or not source.is_file():
            sys.exit("The logo must be an existing PNG, JPG or WEBP file.")
        data["logo"] = "logo" + source.suffix.lower()
        shutil.copyfile(source, folder / data["logo"])
    if args.action in ("enable", "disable"):
        data["status"] = "active" if args.action == "enable" else "disabled"
    write(meta, data)
    print(f"Saved {meta}")


if __name__ == "__main__":
    main()
