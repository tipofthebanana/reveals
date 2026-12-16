#!/usr/bin/env python3
"""Add a reveal to data.json and sync the inline copy in index.html.

Example (Sunday teardown):
  python3 add-entry.py \\
    --type teardown \\
    --title "Your cinnamon is almost certainly cassia" \\
    --date 2026-09-23 \\
    --url https://tipofthebanana.com/p/cinnamon-is-cassia \\
    --finding "US labels need not say which tree your cinnamon came from." \\
    --product "ground cinnamon" \\
    --tags "Labels & Regulation,Process,Pantry" \\
    --ingredients "cassia,Cinnamomum verum" \\
    --claims "cinnamon"

Example (X note):
  python3 add-entry.py \\
    --type x-note \\
    --title "In-N-Out makes its own hamburger patties, in its own plants" \\
    --date 2026-11-08 \\
    --url https://x.com/TipOfTheBanana/status/2119482079373332601 \\
    --finding "In-N-Out makes its own hamburger patties, in its own plants." \\
    --product "hamburger patties" --brand "In-N-Out" --tags Process

Leave unknown fields off. Do not invent findings, products, or tags.

Dollar amounts: the shell expands $5, $9, $1, $2 ... inside double quotes, which
silently drops or replaces prices (this corrupted 3 entries in Dec 2026). Either
put every value in SINGLE quotes, or, preferred, write the entries to a JSON file
and use:
  python3 add-entry.py --from-json new-entries.json
The JSON file is one entry object or a list of entry objects with the keys
type, title, date, url, finding, and optionally product, brand, tags,
ingredients, claims, id (lists or comma-separated strings for the list fields).
Entries from a file are added in file order, newest first, same as repeated CLI calls.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data.json"
INDEX = ROOT / "index.html"
ALLOWED_TAGS = {
    "Cost-outs",
    "Labels & Regulation",
    "Produce & Grain",
    "Process",
    "Pantry",
    "Dairy",
}
ALLOWED_TYPES = {"teardown", "x-note"}


def csv(value: str) -> list[str]:
    if not value:
        return []
    return [part.strip() for part in value.split(",") if part.strip()]


def slug_id(kind: str, url: str, title: str) -> str:
    if kind == "x-note":
        m = re.search(r"/status/(\d+)", url)
        if m:
            return f"x-{m.group(1)}"
    if "tipofthebanana.com/p/" in url:
        slug = url.rstrip("/").split("/p/")[-1]
        return f"td-{slug}"
    base = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return f"{kind[:2]}-{base[:60]}"


def load() -> dict:
    payload = json.loads(DATA.read_text())
    if "entries" not in payload:
        raise SystemExit("data.json is missing an entries array")
    return payload


# Text left behind when the shell expands $1-$9 inside double quotes, or when a
# command line ends up inside a field.
SHELL_JUNK = re.compile(r"add-entry\.py|--(?:type|title|finding|url|tags)\b|/workspace/|&&|\bcd\s")
# A price whose "$" was eaten: "for  a pound", "average .89", "more than 0 million".
LOST_DOLLAR = [
    re.compile(r"\s{2,}(?=(?:a|per)\s+(?:pound|lb|ounce|oz|gallon|dozen|case|bag|box)\b)"),
    re.compile(r"(?:^|\s)\.\d"),
    re.compile(r"\b(?:for|about|than|around|over|under|costs?|cost|worth|priced at)\s+0\s+(?:million|billion|thousand)\b", re.I),
]
# Money amounts written without "$" ("for 5 million", "cost 6.99"). Fine in real
# text sometimes ("about 95 million pounds"), so these only print a warning.
MAYBE_LOST_DOLLAR = [
    re.compile(r"\b(?:for|about|than|around|over|under|costs?|cost|worth|bought|sold|paid|priced at)\s+(?<!\$)\d[\d,.]*\s+(?:million|billion)\b(?!\s+(?:pounds|lbs|tons|bushels|gallons|trees|people|acres|birds|cattle|hogs|eggs|cases|cans|units|head|animals|chickens|boxes|bags))", re.I),
    re.compile(r"(?<![$\d.,])\b\d+\.\d\d\b(?!\s*(?:%|percent|oz|ounces|pounds|lbs|g|kg|inches|million|billion))"),
]


def check_text(entry: dict) -> None:
    fields = ["title", "finding", "product", "brand"]
    for key in fields:
        value = entry.get(key, "")
        if SHELL_JUNK.search(value):
            raise SystemExit(f"{key} looks like it contains shell command text: {value[:120]!r}")
        for pat in LOST_DOLLAR:
            if pat.search(value):
                raise SystemExit(
                    f"{key} looks like a dollar amount lost its '$' (shell expansion?): {value[:160]!r}. "
                    "Use single quotes or --from-json."
                )


def warn_text(entry: dict) -> None:
    for key in ["title", "finding", "product", "brand"]:
        value = entry.get(key, "")
        for pat in MAYBE_LOST_DOLLAR:
            m = pat.search(value)
            if m and "$" + m.group(0).strip() not in value:
                print(
                    f"warning: {entry['id']} {key} has {m.group(0).strip()!r} with no '$'. "
                    "If the source says a dollar amount, the shell may have eaten it; check the entry.",
                    file=sys.stderr,
                )
                break


def validate(entry: dict, existing: list[dict]) -> None:
    check_text(entry)
    if entry["type"] not in ALLOWED_TYPES:
        raise SystemExit(f"type must be one of {sorted(ALLOWED_TYPES)}")
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", entry["date"]):
        raise SystemExit("date must be YYYY-MM-DD (America/New_York calendar date)")
    if not entry["title"] or not entry["finding"] or not entry["url"]:
        raise SystemExit("title, finding, and url are required")
    if not entry["url"].startswith("http"):
        raise SystemExit("url must be an https link to the teardown or X post")
    bad = [t for t in entry["tags"] if t not in ALLOWED_TAGS]
    if bad:
        raise SystemExit(f"unknown tags {bad}. Allowed: {sorted(ALLOWED_TAGS)}")
    ids = {e["id"] for e in existing}
    urls = {e["url"] for e in existing}
    if entry["id"] in ids or entry["url"] in urls:
        raise SystemExit("that id or url is already in data.json")


def sync_index(payload: dict) -> None:
    html = INDEX.read_text()
    start = html.find('<script id="archive-data" type="application/json">')
    end = html.find("</script>", start)
    if start == -1 or end == -1:
        raise SystemExit("could not find <script id=\"archive-data\"> in index.html")
    open_tag = '<script id="archive-data" type="application/json">'
    injected = open_tag + json.dumps(payload, indent=2, ensure_ascii=False) + "\n  "
    html = html[:start] + injected + html[end:]
    INDEX.write_text(html)


def as_list(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(part).strip() for part in value if str(part).strip()]
    return csv(str(value))


def build_entry(raw: dict) -> dict:
    get = lambda k: str(raw.get(k) or "").strip()
    kind, url, title = get("type"), get("url"), get("title")
    return {
        "id": get("id") or slug_id(kind, url, title),
        "type": kind,
        "title": title,
        "date": get("date"),
        "product": get("product"),
        "brand": get("brand"),
        "finding": get("finding"),
        "tags": as_list(raw.get("tags")),
        "ingredients": as_list(raw.get("ingredients")),
        "claims": as_list(raw.get("claims")),
        "url": url,
    }


def main() -> int:
    p = argparse.ArgumentParser(description="Append a reveal and sync index.html")
    p.add_argument("--from-json", default="", help="JSON file with one entry object or a list of them (avoids shell $ expansion)")
    p.add_argument("--type", choices=sorted(ALLOWED_TYPES))
    p.add_argument("--title")
    p.add_argument("--date", help="YYYY-MM-DD in America/New_York")
    p.add_argument("--url")
    p.add_argument("--finding", help="One-line finding from the public post")
    p.add_argument("--product", default="")
    p.add_argument("--brand", default="")
    p.add_argument("--tags", default="", help="Comma-separated official site tags only")
    p.add_argument("--ingredients", default="")
    p.add_argument("--claims", default="")
    p.add_argument("--id", default="")
    args = p.parse_args()

    if args.from_json:
        if any([args.type, args.title, args.date, args.url, args.finding]):
            raise SystemExit("use either --from-json or the individual --type/--title/... flags, not both")
        raw = json.loads(Path(args.from_json).read_text(encoding="utf-8"))
        raws = raw if isinstance(raw, list) else [raw]
    else:
        missing = [f for f in ("type", "title", "date", "url", "finding") if not getattr(args, f)]
        if missing:
            raise SystemExit("missing required arguments: " + ", ".join("--" + m for m in missing))
        raws = [vars(args)]

    payload = load()
    # Validate everything before writing anything, so a bad entry never leaves a partial batch.
    new_entries = []
    for raw in raws:
        entry = build_entry(raw)
        validate(entry, payload["entries"] + new_entries)
        warn_text(entry)
        new_entries.append(entry)
    for entry in reversed(new_entries):
        payload["entries"].insert(0, entry)
    DATA.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    sync_index(payload)
    for entry in new_entries:
        print(f"added {entry['id']} ({len(payload['entries'])} entries)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
