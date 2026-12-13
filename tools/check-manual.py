#!/usr/bin/env python3
"""Check offline manual targets and fragment links without a network connection."""

from html.parser import HTMLParser
from pathlib import Path
import sys
from urllib.parse import unquote, urlsplit


class Page(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.ids = set()
        self.links = set()
        self.feed(path.read_text(encoding="utf-8"))
        self.close()

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if name == "id":
                self.ids.add(value)
            if value and name in ("href", "src", "action"):
                self.links.add(value)


def main(directory):
    pages = {file.resolve(): Page(file) for file in directory.rglob("*.html")}
    errors = []
    for source, page in pages.items():
        for link in sorted(page.links):
            ref = urlsplit(link)
            if ref.scheme or ref.netloc:
                continue
            target = (source.parent / unquote(ref.path)).resolve() if ref.path else source
            if target.is_dir():
                target /= "index.html"
            if not target.is_file() or (ref.fragment and target in pages and
                                        unquote(ref.fragment) not in pages[target].ids):
                errors.append(f"{source.name} -> {link}")
    if (directory / "index.html").resolve() not in pages:
        errors.append("Missing index.html")
    for error in errors:
        print(error, file=sys.stderr)
    print(f"Checked {len(pages)} HTML pages, {len(errors)} broken local references.")
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1])))
