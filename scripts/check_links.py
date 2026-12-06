#!/usr/bin/env python3
"""Check that every relative link and image in the repo's Markdown files
resolves to a file or folder in the repo (make check-docs, CI).

External links (http, https, mailto) are not fetched: CI must not depend on
other people's servers. Links into GitHub's own routes (../../actions/...,
used by the CI badge so it works on any fork) are skipped too.
"""
import re
import subprocess
import sys
from pathlib import Path

LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
HTML_SRC = re.compile(r"""(?:src|href)=["']([^"']+)["']""")
SKIP = ("http://", "https://", "mailto:", "#", "../../actions/")


def main() -> int:
    root = Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True).strip())
    files = subprocess.check_output(["git", "ls-files", "--cached", "--others", "--exclude-standard",
                                     "*.md"], text=True, cwd=root).split()
    bad = 0
    checked = 0
    for f in files:
        if f.startswith("docs/journal/"):
            continue
        text = (root / f).read_text(encoding="utf-8")
        # Code blocks and inline code hold examples, not links.
        text = re.sub(r"```.*?```", "", text, flags=re.S)
        text = re.sub(r"`[^`\n]*`", "", text)
        for target in LINK.findall(text) + HTML_SRC.findall(text):
            if target.startswith(SKIP):
                continue
            path = target.split("#", 1)[0]
            if not path:
                continue
            checked += 1
            if not (root / f).parent.joinpath(path).resolve().exists():
                print(f"BROKEN {f}: {target}")
                bad += 1
    print(f"check_links: {checked} relative links in {len(files)} Markdown files, {bad} broken")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
