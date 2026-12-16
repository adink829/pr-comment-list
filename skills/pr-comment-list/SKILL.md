---
name: pr-comment-list
description: >
  Review a GitHub pull request and return a triage list — each file with findings, in diff order, with one-line tagged comments anchored to verified line numbers that link to the line in the PR diff. Reads the existing PR comments and every reply first so it never repeats a point already made, and when the author gave a reason to skip a comment, says whether that reason holds up. Nothing is posted unless you ask. Use this whenever the user pastes a github.com pull request URL, gives a PR number or branch and asks for a review, or asks any variant of "what should I comment on", "what lines should I comment on", "review this PR", "review this diff", or "give me comments for this PR" — even if they don't say the word "review". Also reviews local changes before a PR exists ("review my changes", "review my branch before I open a PR"), linking each line to the local file. Also use it to re-review: "were my comments addressed", "check if they fixed it", "re-review this PR", or any ask about what changed since a previous look. Prefer this over other review skills when the user wants to decide for themselves which comments to keep rather than have findings posted or filtered for them.
---

# PR comment list

Produce a list the user can triage in one pass: files in the order GitHub shows
them, and under each file one bullet per comment, each tagged and anchored to a
real line number with a link.

The user reads this to decide what to say on the PR. They keep some comments and
discard others. That shapes everything below:

- **The line number has to be right.** A comment pointing at the wrong line is
  worse than no comment, because they'll paste it and look careless. Verify
  every number against the head commit. Never estimate.
- **Include the small stuff, within scope.** They asked for nits too, so don't
  pre-filter to look decisive — a discarded nit costs them two seconds, a missed
  bug costs a lot more. "Within scope" is the limit: nits about lines this PR
  wrote, not about old code the PR happened to sit next to. See the scope rule in
  Step 4.
- **One line per comment.** They're scanning, not reading. If a point needs
  three sentences to land, it's usually two points, or you don't understand it
  yet.
- **Plain English.** Short words. Say what breaks and what to check. Skip the
  vocabulary that makes reviews sound authoritative — "this violates the
  single-responsibility principle" tells them nothing they can act on.

## Ground rules

**Read only during the review.** Never post a comment, never push, never edit a
file, never approve. You are producing text for the user to use. Posting or
changing code happens only when they ask afterward, naming comments by number
(see Finishing).

**Don't ask permission** to fetch the PR, run `gh`, read files, or search the
repo. That's assumed. Just go. The only reason to stop and ask is if you can't
identify which PR they mean.

**Never use `cd`.** Use `git -C <abs-repo-path> <subcommand>` and `gh --repo
<owner>/<name>`. A `cd` inside a compound command triggers a permission prompt
even when the git read after it is pre-approved, so `cd <repo> && git show ...`
interrupts the user for no reason while `git -C <repo> show ...` runs silently.

## Step 1 — Find what to review

Accept a URL, a number, or a branch name. If they gave a branch:

```bash
gh pr list --head <branch> --state all --json number,title,url,state,isDraft
```

If the PR lives in a repo other than the current directory, pass `--repo
owner/name` to every `gh` call.

**Local changes.** If they want their own unpushed work reviewed ("review my
changes", "check my branch before I open a PR"), or the branch they named is
checked out and has no PR, review it locally. Skip Step 2, because there's no
thread yet. Steps 3 and 5 say what's different. Everything else stays the same.

## Step 2 — Read what's already been said

PRs only. Skip this for local changes.

Do this **before** reviewing the diff, not after. Repeating a point someone
already made is the fastest way to make the user look like they didn't read the
thread, and a question the author already answered in a comment is worse than no
question.

**Read every thread to the end, not just its first comment.** The author's
replies are where they say what they fixed, what they won't change, and why.

Three surfaces. `gh pr view` returns review summaries and top-level comments:

```bash
gh pr view <n> --json reviews,comments,author,headRefOid
```

Inline threads need GraphQL. It returns each thread with all of its replies in
order, and whether it's resolved and by whom. `gh pr view` doesn't return
threads at all, and the REST comments endpoint returns replies as loose
comments, 30 to a page:

```bash
gh api graphql --paginate -f owner=<owner> -f repo=<repo> -F n=<n> -f query='
  query($owner: String!, $repo: String!, $n: Int!, $endCursor: String) {
    repository(owner: $owner, name: $repo) {
      pullRequest(number: $n) {
        reviewThreads(first: 100, after: $endCursor) {
          pageInfo { hasNextPage endCursor }
          nodes {
            path line isResolved isOutdated
            resolvedBy { login }
            comments(first: 100) { nodes { author { login } body url } }
          }
        }
      }
    }
  }' --jq '.data.repository.pullRequest.reviewThreads.nodes[]
    | {path, line, isResolved, isOutdated, resolvedBy: .resolvedBy.login,
       comments: [.comments.nodes[] | {who: .author.login, body, url}]}'
```

What to do with each:

- **The user's own prior comments are the highest-signal input you'll get.** They
  tell you what this reviewer actually cares about on this PR. If they raised a
  concern and it's still live, carry it forward and say so. If they already
  approved a choice, don't relitigate it.
- **A point already raised by anyone** — don't restate it as if it were yours. If
  it's genuinely unaddressed and the author hasn't answered it, keep the bullet
  but mark it `[raised by <who>](<link to the comment>)` so the user can decide
  whether to nudge rather than repeat. Step 5 shows where the mark goes.
- **A reply that keeps the code as it is** — "intended", "can't happen", "out of
  scope", "follow-up", or the answer to an "Intended?" question. Don't drop it
  and don't repeat the point. Judge the reason, as the next section says.
- **"Fixed" is a claim, not evidence.** If the author says they changed
  something, check the file at head. If the problem is still there, keep the
  point open with the raised-by mark.
- **Bot reviews are low signal.** `chatgpt-codex-connector`, dependabot and
  friends. "Didn't find any major issues" is not evidence of anything. Read them
  but don't weight them, and never cite one as support.

### When the author skips a comment

Look for the author's reasons in thread replies, and also in their top-level
comments and review bodies. Those often answer several threads at once ("done,
except the memo one — the list never has more than 10 items").

Every reason goes in the **Skipped by the author** list (Step 5), with your
verdict on whether it holds. Check it against the code at head, not against how
plausible it sounds:

- "Can't be null" — find where the value comes from.
- "The parent handles it" — open the parent.
- "Covered by another test" — find the test, and check it would fail if this
  code broke.
- "Out of scope" or "follow-up" — fair when this PR doesn't make the problem
  worse and nothing ships broken in the meantime. If they cite a ticket, link it.
- "Product asked for it", or anything else that lives outside the repo — you
  can't check intent. Judge the consequence, or say what would settle it.

Give each one a verdict:

- `valid` — the reason holds. Say what you checked, so the user can resolve the
  thread without checking it again.
- `not valid` — it doesn't. Say what's wrong with the reasoning and point at the
  line that shows it. This is often the best comment in the review.
- `unsure` — the code can't settle it. Say what would.

Keep each check to a file read or two. If it needs more than that, call it
`unsure` rather than slow the review down.

Judge the reason the same way whoever raised the point: the user, another
reviewer, or a bot. A bot is low signal, but the author waving one off can still
be wrong.

Leave a thread out when it's settled: the person who raised the point agreed in
a reply, or resolved the thread themselves. Don't relitigate a choice the
reviewer already accepted. A thread the author resolved on their own is not
settled, so check `resolvedBy`.

Each skipped point appears once, in that list. Don't also add it as a bullet
under its file.

### If the head moved since a prior review

Compare what you're looking at now against the SHA that was reviewed:

```bash
git -C <repo> diff <old-head-sha>..<new-head-sha> -- <the files the comments touched>
```

**Do not trust the commit list.** After a rebase every commit in the PR gets a
new SHA, so `git log <old>..<new>` reports all of them as new work and their
titles will read like fixes that already existed when you last looked. A commit
titled "Await the user interactions" may have awaited three calls in a test it
was adding and touched nothing else. The file diff is the only reliable evidence
of what actually changed; check the current state of the file for anything you
claim was or wasn't fixed.

When re-reviewing, lead with a short verdict per prior comment — addressed, still
open, or moot — before the new findings. That's usually the whole answer the user
wants. A prior comment the author skipped with a reason goes in the Skipped by the
author list instead, so it isn't judged twice.

## Step 3 — Build the line map

```bash
python <skill-dir>/scripts/pr_line_map.py <pr-number-or-url> --repo-dir <checkout>
```

For local changes:

```bash
python <skill-dir>/scripts/pr_line_map.py --local --repo-dir <checkout> [--base <ref>]
```

This diffs the working tree against its merge base with the base branch
(origin's default branch unless `--base` names another). So it covers commits on
the branch, staged and unstaged edits, and untracked files.

Either way it prints the files **in diff order**. For each file you get every
added line with its new-file line number, and the hunk ranges GitHub will
accept a comment on. Line links come from a second call with `--links`, which
Step 5 shows. Use its file order as your output order. It's
the diff's own order, which is what the user sees on github.com.

To pull line numbers for just the files you care about, add `--json` and filter
with `jq` — not an inline `python3 -c` script. `jq` is pre-approved and runs
without interrupting the user; ad-hoc `python3 -c` cannot be allowlisted safely
(it is arbitrary code) so every call prompts. Example:

```bash
python3 <skill-dir>/scripts/pr_line_map.py <pr> --repo-dir <checkout> --json \
  | jq -r '.files[] | select(.path | test("SegmentsTable")) as $f
           | "### \($f.path)", ($f.added[] | "  \(.line) | \(.text)")'
```

The script exists because this arithmetic is fiddly (hunk headers restart the
count, removed lines advance only the old file, renames change the path
mid-diff) and getting it wrong silently produces confident, wrong anchors.

If it fails for any reason, fall back to reading `gh pr diff <n>` and counting
hunk headers yourself — but then spot-check two or three anchors against
`git -C <repo> show <sha>:<path>` before writing them down.

## Step 4 — Review each file

Read the diff. Pull in surrounding context with `git -C <repo> show <sha>:<path>` when a
change's effect isn't visible in the hunk alone.

Things that reliably matter, roughly in order of how often they turn up
something real:

- **Changed shared code — who else calls it?** If the PR edits an exported
  component, hook, or helper, grep for other callers. A layout or signature
  change that's correct for the page in the PR may quietly break two others.
  This is the single highest-yield check.
- **Tests that don't test anything.** Does the assertion still pass if the code
  under test is deleted? Does it re-prove a mock's own logic rather than the
  real behavior? Is it a hardcoded count that passes without the code running?
  Say specifically what the test fails to catch.
- **Removed guards, constants, or boundaries.** If the diff deletes an explicit
  height, a null check, a debounce, or an error boundary, ask why it was there.
  `git log -S'<the removed token>' -- <path>` often finds the bug it was fixing.
- **Deleted tests and stories.** What coverage went away, and is it covered
  elsewhere now?
- **Off-by-one and empty-set math.** Page clamping, slicing, counts, division
  where the denominator could be zero.
- **Async gaps.** Un-awaited calls, effects that can fire twice, state written
  during render.
- **Nits worth a bullet.** Magic numbers, naming that fights the codebase,
  duplicated logic, a comment that the change made untrue.

Check the repo's `CLAUDE.md` / `AGENTS.md` if present. Flag a rule violation
only when the file actually states the rule — quote it in the bullet.

Skip things CI already catches: formatting, type errors, lint, import order.
The user doesn't need you for those.

### Scope: only lines this PR touched

**A defect on a line the PR did not add or change is out of scope, even when it
is real.** Check it against the added-lines list from Step 3 before writing a
bullet. If the line isn't there, drop it.

This matters most in test files, and the trap is specific: a PR adds two tests to
a file, you read the whole file, and you notice eight un-awaited `userEvent`
calls, a brittle `parentElement` chain, and a magic row count — none of which
this PR wrote. Reporting those turns a focused review into a cleanup audit of
someone else's old code. The author has to defend work they didn't do, and the
real findings get buried. **Adding a test to a file does not put the rest of the
file in scope.**

Same for source files: an existing `TODO`, a pre-existing null-check gap, a
duplicated helper that predates the branch. Not this PR's job.

**The one exception is when the diff makes an untouched line newly wrong.** That
isn't a pre-existing issue, it's this PR breaking something, and it's often the
most valuable thing you'll find. Examples:

- The PR flips feature flags on in a shared story default, so an existing test in
  another file now renders content it didn't before.
- The PR changes an exported component's props or layout, and an untouched caller
  gets a phantom column or a shifted layout.
- The PR changes a `requestId` format or an enum, and an untouched parser that
  reads it now silently returns zero.

Tag those `risk`, and **say what in the diff makes the old line wrong** — name the
changed line and the consequence. A bullet that just points at old code without
that causal link is the thing this section exists to stop.

When you drop something real for being out of scope and it seems worth knowing,
put it on one line after the file list, starting `**Outside this PR:**` — not as
a numbered bullet with a line anchor. The label keeps it from being mistaken for
a finding. The user can decide whether it deserves its own cleanup ticket.

## Step 5 — Write the output

Use this shape exactly:

```markdown
# PR <number> — <title>

<link to the PR>

<K> skipped by the author: <counts by verdict>. <N> comments across <M> of <T> files. <counts by tag>. <X already raised.>

## Skipped by the author

### [`src/hooks/useSegment.ts`](file-link)

1. `bug` [L88](line-link) · [raised by octocat](comment-link) — `segment` is null when the id in the URL is stale.
   - [monalisa replied](reply-link): "segment can't be null here." `not valid` — `getSegment` in `segments.ts` returns null for a stale id ([L112](line-link)), and this PR reads the id from the URL.

### [`src/utils/paginate.ts`](file-link)

2. `nit` [L22](line-link) · [raised by hubot](comment-link) — Page size `25` is a magic number.
   - [monalisa replied](reply-link): "Moving page sizes to config in FE-1234." `valid` — it's used once, and nothing breaks before the follow-up. Fine to resolve.

## [`<path/as/shown/in/diff.ext>`](file-link)

3. `bug` [L55](line-link) — Drops `width: '100%'`. Two other files use SearchBar, their layout may shift.
4. `nit` [L59](line-link) · [raised by octocat](comment-link) — `textInputSize ?? 'small'` could be a default parameter.

## [`<path/to/another.ext>`](file-link)

5. `question` [L12-L20](line-link) — Removed the 82px cell height. Rows may jump while loading. Intended?

*Reviewed with nothing to flag: [`path/a.ts`](file-link), [`path/__tests__/b.test.tsx`](file-link), [`path/c/index.ts`](file-link)*

**Outside this PR:** `useFilters.ts` already fetches twice on mount. Predates this branch, maybe worth a ticket.

Reply with numbers to expand, post, or fix — "post 1, 3" or "fix 2".
```

For local changes, the heading is `# Local changes — <branch> vs <base>` with no
link line under it. Drop the Skipped by the author section and both counts that
come from the thread. There is nothing to post yet, so the offer is
`Reply with numbers to expand or fix — "fix 2".`

Rules for the output:

- **Number every comment**, straight through the whole list from 1 to N, not
  per file. The Skipped by the author list comes first and takes the first
  numbers. The file list carries on from there. The number lets the user point
  back at a bullet ("post 1 and 3", "expand 2") without retyping it.
- **Skipped by the author** goes after the count line, before the main file
  list. Group its items under `###` file headings, linked like the main ones,
  in diff order. Sort by line within each file. Each item has two lines:
  - **The first line reads like any other bullet:** the number, a tag for the
    original point, the line link, `· [raised by <login>](<link to the
    comment>)`, then the point in one line. Get the line link from the script,
    using the thread's `line`. When an outdated thread has no line, write
    `outdated` in its place. A point raised in a top-level comment goes under
    `### Conversation`, with no line link.
  - **The second line is a nested bullet saying who replied:** `[<login>
    replied](<link to the reply>):`, then the reason in quotes, cut to the words
    that carry it, then the verdict and what you checked. Indent it to line up
    with the text above, three spaces after `1.` or four after `10.`, so it
    renders on its own line.

  Comment and reply links are the `url` fields from Step 2, used as is. Leave the
  section and its count out when nothing was skipped.
- **The number is the list marker.** Write each comment as an ordered-list item
  with its real number — `5.` under the second file, not `1.` again. Then the
  tag, then the line (and the repeat mark, if any), then the text, so the reader
  sees how serious it is before where it is.
- **Only files with comments get a heading**, in diff order. A heading with
  "Nothing to flag." under it is a line the user has to read to learn nothing —
  on a 17-file PR that's most of the page.
- **Close with one italic line naming the clean files**, so they still know you
  looked at all of them rather than quietly skipping some. Paths only, comma
  separated, no bullets. Drop the line entirely when every file has a comment.
- **Every file name is a link**, in headings and in the clean-files line. On a
  PR it opens that file in the Files changed view. For local changes it opens
  the file in the repo. The script prints these links too (see below).
- **Put every path in backticks** inside its link text, and italicize with
  `*…*`, not `_…_`. Otherwise the underscores in paths like `__tests__` or
  `my_util.ts` render as bold or italic and garble the path.
- **End in this order:** the clean-files line, then the `**Outside this PR:**`
  line from Step 4, then the one-line offer from Finishing. Leave out the first
  two when they have nothing to say.
- **The count line up front** tells them how big the job is before they start.
  Say `<M> of <T> files` so the gap between the two makes the clean count obvious.
- **Line numbers are new-file numbers** and must sit inside a hunk range from
  the script. The *finding* has to be about something the PR added or changed;
  the *anchor* may be a nearby context line inside the same hunk when that reads
  better — the `it(...)` declaration above a changed assertion, say.
- **A line outside every hunk is only reportable under the "newly wrong"
  exception** in Step 4. On a PR, append `(not inline-commentable — needs a
  top-level comment)` so they don't hunt for a line GitHub won't let them
  annotate. If the line is merely pre-existing and imperfect, it doesn't go in
  the list at all — that escape hatch is not a way around the scope rule.
- **Ranges** as `[L12-L20](line-link)` when the point spans lines. The label
  shows the whole range, and the link opens the first line.
- **Sort bullets by line number** within each file.
- **The line number is the link.** Don't add a separate `[link](…)` at the end
  of the bullet.
- **Get every file and line link from the script, in one call, after you pick
  the anchors.** Pass the same PR (or `--local`) as in Step 3:

  ```bash
  python3 <skill-dir>/scripts/pr_line_map.py <pr> --repo-dir <checkout> \
    --links src/SearchBar.tsx:55 src/DataTable.tsx:12-20
  ```

  Under `Files:` it prints a finished link for every file in the diff, such as
  ``src/DataTable.tsx  ->  [`src/DataTable.tsx`](…)``. Under `Lines:` it prints
  one for each anchor, such as `src/DataTable.tsx:12-20  ->  [L12-L20](…)`.
  Paste the `[…](…)` part as it is. Never build or edit a link by hand: the PR
  link has a hash of the path in it, and a single stray space breaks the link.
  - **PR:** the link opens the line in the PR's Files changed view. If the
    script says `outside the diff`, it gives a permalink instead. Then the
    anchor must be the "newly wrong" exception, or it is wrong. Check it again.
  - **Local:** the link opens the local file at that line.
- **Link to related things** when they'd save the user a click: the earlier PR
  that added the code, the commit that introduced a guard being removed, the
  `CLAUDE.md` rule being broken.
- **Mark repeats** with `· [raised by <who>](<link>)` right after the line link,
  before the em-dash, rather than adding a fifth tag. Four tags is what keeps the
  list scannable. Up front, the user knows to nudge the existing thread before
  reading the comment, and everything after the em-dash stays paste-ready. Write
  the login without `@`, so it doesn't notify them if it ends up on the PR.
- **Drop anything already resolved in the thread** instead of listing it as
  addressed. There are two exceptions. On a re-review, the per-comment verdict
  from Step 2 is the point and belongs above the file list. A point the author
  skipped with a reason goes in Skipped by the author even if they resolved the
  thread themselves.

## Tags

Four, so the list stays scannable:

- `bug` — will behave wrong. Say what breaks.
- `risk` — might break something outside this PR, usually another caller of
  changed shared code.
- `question` — looks deliberate, but the consequence isn't obvious and only the
  author knows. Phrase it as a real question.
- `nit` — style, naming, magic numbers, small cleanups. Safe to ignore.

In the Skipped by the author list, the first line tags the original point the
same way. The reply line ends with a verdict instead: `valid`, `not valid`, or
`unsure` (Step 2).

## Writing the bullets

Aim for something the user can paste onto the PR unedited.

Good: `Drops width: '100%'. Two other files use SearchBar, their layout may shift.`
Weak: `Consider whether the removal of the width property may have unintended consequences for other consumers of this component.`

The first names the change, the effect, and where to look, in fewer words. The
second is hedged and says nothing checkable.

Write for the PR author, not about them. `This clears the filter on remount` not
`You forgot to preserve the filter`.

When you're unsure whether something is real, say so in the bullet — `not sure
if X is reachable, worth a look` is honest and still useful. Don't quietly drop
it, and don't state it as fact.

## Finishing

End with a one-line offer, as in the Step 5 template: they can ask you to expand
any bullet into a full paste-ready paragraph, post a chosen subset, or make the
changes some of them suggest, naming them by number ("post 1, 3, and 6", "make
the changes in 2, 4, and 5"). Posting a Skipped by the author item means replying
in its thread. For local changes, leave out posting. Keep it to that one line.
Posting and editing are separate, explicit requests — never fold them into this
step. Never approve, whatever they ask.
