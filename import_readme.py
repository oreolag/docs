#!/usr/bin/env python3
"""Download marked README sections from GitHub main into the docs content folder.

Usage:
    python3 import_readme.py cli
    python3 import_readme.py mgmt
    python3 import_readme.py ansible-collection
    python3 import_readme.py playbooks
    python3 import_readme.py workflows

Each pair <!-- docs:<target>_readme_<section>:start --> / <!-- ...:end -->
creates <target>/<target>_readme_<section>.md alongside index.mdx.
For ansible-collection, markers use ansible_collection_readme_<section>
and files are generated under mgmt/ansible-collection/.
Playbooks and Workflows sections are generated under cli/playbooks/ and
cli/workflows/, respectively.
Generated files are ignored by Git. Source repositories are never modified.
"""

import argparse
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.request import Request, urlopen


def extract_sections(markdown, target):
    lines = markdown.splitlines()
    pattern = re.compile(r"^\s*<!--\s*docs:(" + re.escape(target) + r"_readme_[a-z0-9_]+):(start|end)\s*-->\s*$")
    markers = {}
    for number, line in enumerate(lines):
        match = pattern.fullmatch(line)
        if match:
            name, kind = match.groups()
            markers.setdefault(name, {"start": [], "end": []})[kind].append(number)
    if not markers:
        raise ValueError(f"No docs:{target}_readme_<section>:start/end markers found in README.")
    sections = {}
    ranges = []
    for name, pair in markers.items():
        if len(pair["start"]) != 1 or len(pair["end"]) != 1:
            raise ValueError(f"Section {name} needs exactly one start marker and one end marker.")
        start, end = pair["start"][0], pair["end"][0]
        if start >= end:
            raise ValueError(f"Section {name}: start marker must precede end marker.")
        content = "\n".join(lines[start + 1:end]).strip("\n")
        if not content.strip():
            raise ValueError(f"Section {name} is empty.")
        sections[name] = content + "\n"
        ranges.append((start, end, name))
    ranges.sort()
    for previous, current in zip(ranges, ranges[1:]):
        if current[0] < previous[1]:
            raise ValueError(f"Sections {previous[2]} and {current[2]} overlap.")
    return sections


def write_section(destination, content, title):
    document = f"---\ntitle: {title}\n---\n\n" + content
    if destination.exists() and destination.read_text(encoding="utf-8") == document:
        return False
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                         dir=destination.parent, prefix=".readme-", suffix=".tmp",
                                         delete=False) as output:
            temporary = Path(output.name)
            output.write(document)
        temporary.replace(destination)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("target", choices=["cli", "mgmt", "ansible-collection", "playbooks", "workflows"])
    args = parser.parse_args()
    docs_root = Path(__file__).resolve().parent
    marker_target = args.target.replace("-", "_")
    output_paths = {"ansible-collection": "mgmt/ansible-collection", "playbooks": "cli/playbooks", "workflows": "cli/workflows"}
    output_dir = docs_root / output_paths.get(args.target, args.target)
    try:
        # Resolve main first: the branch-based raw URL can briefly serve stale content.
        request = Request(
            f"https://api.github.com/repos/oreolag/{args.target}/commits/main",
            headers={"Accept": "application/vnd.github+json",
                     "Cache-Control": "no-cache", "User-Agent": "oreol-readme-importer"},
        )
        token = os.environ.get("GITHUB_TOKEN")
        if token:
            request.add_header("Authorization", f"Bearer {token}")
        with urlopen(request, timeout=30) as response:
            commit = json.load(response)["sha"]
        if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
            raise ValueError("GitHub returned an invalid commit SHA.")
        print(f"Importing oreolag/{args.target} README at {commit}")
        source = f"https://raw.githubusercontent.com/oreolag/{args.target}/{commit}/README.md"
        with urlopen(source, timeout=30) as response:
            markdown = response.read().decode("utf-8")
        # Validate every section before changing any generated file.
        sections = extract_sections(markdown, marker_target)
        for name, content in sections.items():
            section = name[len(f"{marker_target}_readme_"):]
            title = "Introduction" if section == "intro" else section.replace("_", " ").capitalize()
            destination = output_dir / f"{name}.md"
            changed = write_section(destination, content, title)
            print(f'{"Generated" if changed else "Unchanged"}: {destination}')
    except (OSError, UnicodeError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"Import failed: {error}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
