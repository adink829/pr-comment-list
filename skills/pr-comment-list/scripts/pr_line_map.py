#!/usr/bin/env python3
"""Map a diff to new-file line numbers, with a link for each file.

Anchoring a review comment to the wrong line is worse than not commenting, and
the arithmetic is easy to get wrong by hand: every hunk header restarts the
count, removed lines advance the old file but not the new one, and renames
change the path mid-diff. This does that bookkeeping once so the reviewer can
spend its attention on the code instead.

Output per file: the files in diff order, the new-file line number of every
added line with its content, and each hunk's new-file range. GitHub only
accepts an inline comment on a line inside a hunk, so the ranges tell you what
is anchorable.

Two sources:
  - a GitHub PR: line links open the line in the PR's diff view.
  - --local: the working tree against its merge base with the base branch,
    plus untracked files. Line links open the local file.

--links prints a finished markdown link for every file in the diff and for
each path:line anchor given, so links are never assembled by hand.

Usage:
    python pr_line_map.py <pr-number-or-url> [--repo-dir DIR] [--json]
    python pr_line_map.py --local [--base REF] [--repo-dir DIR] [--json]
    python pr_line_map.py <pr-or---local> --links [PATH:LINE PATH:START-END ...]
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys

HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def run(cmd, cwd=None):
    result = subprocess.run(
        cmd, cwd=cwd, capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        sys.exit(
            f"Command failed: {' '.join(cmd)}\n{result.stderr.strip()}"
        )
    return result.stdout


def succeeds(cmd):
    return subprocess.run(cmd, capture_output=True, check=False).returncode == 0


def parse_pr_ref(ref):
    """Accept a PR number, or a full github.com PR URL."""
    ref = ref.strip()
    if ref.isdigit():
        return ref, None
    match = re.search(r"github\.com/([^/]+/[^/]+)/pull/(\d+)", ref)
    if match:
        return match.group(2), match.group(1)
    sys.exit(f"Could not read a PR number from: {ref}")


def pr_metadata(pr_number, repo, cwd):
    cmd = [
        "gh", "pr", "view", pr_number,
        "--json", "number,title,url,headRefOid,headRefName,baseRefName,state,isDraft",
    ]
    if repo:
        cmd += ["--repo", repo]
    data = json.loads(run(cmd, cwd=cwd))
    # The permalink repo is the base repo the PR targets, which is what the
    # PR url points at -- not the head repo, which differs for forks.
    match = re.search(r"github\.com/([^/]+/[^/]+)/pull/", data["url"])
    data["nameWithOwner"] = match.group(1) if match else (repo or "")
    return data


def parse_diff(diff_text):
    """Walk a unified diff, tracking new-file line numbers."""
    files = []
    current = None
    new_line = None

    for raw in diff_text.split("\n"):
        if raw.startswith("diff --git "):
            # "diff --git a/old b/new" -- take the b/ side so renames land on
            # the path the comment will actually be posted against.
            match = re.match(r"^diff --git a/(.*) b/(.*)$", raw)
            current = {
                "path": match.group(2) if match else raw,
                "old_path": match.group(1) if match else None,
                "added": [],
                "hunks": [],
                "binary": False,
                "deleted": False,
                "untracked": False,
            }
            files.append(current)
            new_line = None
            continue

        if current is None:
            continue

        if raw.startswith("Binary files "):
            current["binary"] = True
            continue
        if raw.startswith("+++ /dev/null"):
            current["deleted"] = True
            continue
        if raw.startswith(("--- ", "+++ ", "index ", "old mode ", "new mode ",
                           "new file mode ", "deleted file mode ",
                           "similarity index ", "rename from ", "rename to ",
                           "copy from ", "copy to ")):
            continue

        hunk = HUNK_RE.match(raw)
        if hunk:
            new_line = int(hunk.group(3))
            length = int(hunk.group(4)) if hunk.group(4) else 1
            current["hunks"].append(
                {"start": new_line, "end": new_line + max(length - 1, 0)}
            )
            continue

        if new_line is None:
            continue

        if raw.startswith("\\"):  # "\ No newline at end of file"
            continue
        if raw.startswith("+"):
            current["added"].append({"line": new_line, "text": raw[1:]})
            new_line += 1
        elif raw.startswith("-"):
            pass  # advances the old file only
        else:
            # Context line. A fully empty string is a context line whose
            # content was empty and whose leading space got stripped.
            new_line += 1

    return files


def fmt_ranges(hunks):
    return ", ".join(f"{h['start']}-{h['end']}" for h in hunks) or "(none)"


def pr_changes(args):
    pr_number, repo_from_url = parse_pr_ref(args.pr)
    repo = args.repo or repo_from_url

    meta = pr_metadata(pr_number, repo, args.repo_dir)

    diff_cmd = ["gh", "pr", "diff", pr_number]
    if repo:
        diff_cmd += ["--repo", repo]
    files = parse_diff(run(diff_cmd, cwd=args.repo_dir))

    sha = meta["headRefOid"]
    slug = meta["nameWithOwner"]
    permalink = f"https://github.com/{slug}/blob/{sha}"
    for f in files:
        # GitHub anchors each file in the diff view at the SHA-256 of its path.
        digest = hashlib.sha256(f["path"].encode("utf-8")).hexdigest()
        f["link"] = f"https://github.com/{slug}/pull/{meta['number']}/files#diff-{digest}"
        f["permalink"] = f"{permalink}/{f['path']}"

    header = [
        f"PR {meta['number']}: {meta['title']}",
        f"URL:        {meta['url']}",
        f"State:      {meta['state']}{' (DRAFT)' if meta['isDraft'] else ''}",
        f"Base:       {meta['baseRefName']}",
        f"Head SHA:   {sha}",
    ]
    payload = {"mode": "pr", "pr": meta, "permalink_prefix": permalink}
    return header, payload, files


def default_base(root):
    origin_head = subprocess.run(
        ["git", "-C", root, "symbolic-ref", "--short", "refs/remotes/origin/HEAD"],
        capture_output=True, text=True, check=False,
    )
    if origin_head.returncode == 0:
        return origin_head.stdout.strip()
    for ref in ("origin/main", "origin/master", "main", "master"):
        if succeeds(["git", "-C", root, "rev-parse", "--verify", "--quiet", ref]):
            return ref
    sys.exit("Could not find a base branch. Pass --base <ref>.")


def untracked_files(root):
    """New files git doesn't track yet: every line counts as added."""
    out = run(["git", "-C", root, "ls-files", "--others", "--exclude-standard", "-z"])
    files = []
    for path in filter(None, out.split("\0")):
        entry = {"path": path, "old_path": None, "added": [], "hunks": [],
                 "binary": False, "deleted": False, "untracked": True}
        try:
            with open(os.path.join(root, path), "rb") as fh:
                data = fh.read()
        except OSError:
            continue
        if b"\0" in data:
            entry["binary"] = True
        else:
            lines = data.decode("utf-8", errors="replace").splitlines()
            entry["added"] = [{"line": n, "text": t} for n, t in enumerate(lines, 1)]
            if lines:
                entry["hunks"] = [{"start": 1, "end": len(lines)}]
        files.append(entry)
    return files


def local_link(root, path):
    """Relative to the working directory when inside it, else absolute."""
    absolute = os.path.join(root, path)
    relative = os.path.relpath(absolute)
    return absolute if relative.startswith("..") else relative


def local_changes(args):
    root = run(["git", "-C", args.repo_dir, "rev-parse", "--show-toplevel"]).strip()
    base = args.base or default_base(root)
    merge_base = run(["git", "-C", root, "merge-base", base, "HEAD"]).strip()
    branch = run(["git", "-C", root, "rev-parse", "--abbrev-ref", "HEAD"]).strip()

    # Explicit prefixes so diff.noprefix / diff.mnemonicPrefix can't break parsing.
    diff_text = run(["git", "-C", root, "diff", "--no-color", "--no-ext-diff", "-M",
                     "--src-prefix=a/", "--dst-prefix=b/", merge_base])
    files = parse_diff(diff_text) + untracked_files(root)
    for f in files:
        f["link"] = local_link(root, f["path"])

    header = [
        f"Local changes on {branch}",
        f"Repo:       {root}",
        f"Base:       {base} (merge base {merge_base})",
        "Includes:   commits on this branch, staged and unstaged edits, untracked files",
    ]
    payload = {"mode": "local",
               "local": {"root": root, "branch": branch, "base": base,
                         "merge_base": merge_base}}
    return header, payload, files


def parse_anchor(spec):
    path, _, lines = spec.rpartition(":")
    start, _, end = lines.partition("-")
    if not path or not start.isdigit() or (end and not end.isdigit()):
        raise ValueError(spec)
    return path, int(start), int(end or start)


def md_target(url):
    """A markdown link target can't contain a bare space; <...> allows one."""
    return f"<{url}>" if " " in url else url


def print_links(specs, payload, files):
    print("Files:")
    for f in files:
        name = f"`{f['path']}`"
        if payload["mode"] == "local" and f["deleted"]:
            print(f"  {f['path']}  ->  {name}  (deleted: no local file to link)")
        else:
            print(f"  {f['path']}  ->  [{name}]({md_target(f['link'])})")
    if not specs:
        return

    print("Lines:")
    by_path = {f["path"]: f for f in files}
    for spec in specs:
        try:
            path, start, end = parse_anchor(spec)
        except ValueError:
            print(f"  {spec}  ->  error: expected PATH:LINE or PATH:START-END")
            continue
        f = by_path.get(path)
        in_hunk = f is not None and any(
            h["start"] <= start and end <= h["end"] for h in f["hunks"])
        # A range is labeled in full but links to its first line.
        label = f"L{start}" if start == end else f"L{start}-L{end}"
        note = ""
        if payload["mode"] == "pr":
            if in_hunk:
                url = f"{f['link']}R{start}"
            else:
                url = f"{payload['permalink_prefix']}/{path}#L{start}"
                note = "  (outside the diff: permalink, not inline-commentable)"
        else:
            url = md_target(f"{local_link(payload['local']['root'], path)}:{start}")
            if not in_hunk:
                note = "  (outside the changed lines)"
        print(f"  {spec}  ->  [{label}]({url}){note}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("pr", nargs="?", help="PR number or github.com PR URL")
    parser.add_argument("--local", action="store_true",
                        help="map local changes instead of a PR")
    parser.add_argument("--base", help="base branch for --local (default: origin's default branch)")
    parser.add_argument("--repo-dir", default=".", help="local checkout to run gh or git in")
    parser.add_argument("--repo", help="owner/name, if not inferable")
    parser.add_argument("--json", action="store_true", help="emit JSON")
    parser.add_argument("--links", nargs="*", metavar="PATH:LINE",
                        help="print finished markdown links for every file and each anchor")
    args = parser.parse_args()
    if args.local == bool(args.pr):
        parser.error("pass a PR number or URL, or --local (one, not both)")

    header, payload, files = local_changes(args) if args.local else pr_changes(args)

    if args.links is not None:
        print_links(args.links, payload, files)
        return

    if args.json:
        print(json.dumps({**payload, "files": files}, indent=2))
        return

    print("\n".join(header))
    print("Links:      rerun with --links [PATH:LINE PATH:START-END ...] for finished file and line links")
    print(f"Files:      {len(files)} (listed in diff order below)")
    print()

    for index, f in enumerate(files, 1):
        print("=" * 70)
        print(f"[{index}/{len(files)}] {f['path']}")
        if f["old_path"] and f["old_path"] != f["path"]:
            print(f"  renamed from: {f['old_path']}")
        if f["untracked"]:
            print("  (untracked -- the whole file is new)")
        if f["binary"]:
            print("  (binary file -- no line map)")
            print()
            continue
        if f["deleted"]:
            print("  (file deleted -- nothing to anchor in the new file)")
            print()
            continue
        print(f"  commentable new-file ranges: {fmt_ranges(f['hunks'])}")
        print(f"  added lines: {len(f['added'])}")
        print()
        for entry in f["added"]:
            print(f"  {entry['line']:>6} + {entry['text']}")
        print()


if __name__ == "__main__":
    main()
