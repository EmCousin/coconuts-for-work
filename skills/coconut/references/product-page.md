# The Product page

The Product page is the page with the key `ship` and the title Product, a tab of the company by default. It is a board (`board-page.md`): what waits on a person, the to-dos of the product, and a log of releases. The log is a setting of the company: the switch `release_log` of the company, on by default (the owner, 2026-12-13). Before you write the Product page, read it:

```
coconuts company settings --json   # settings.features.release_log
```

On, or when the command does not know the switch (an older Coconuts): the page has the log, and nobody asks for it. A new company starts with the tile there and empty. When you write a Product page that has no such tile, add it. That holds for the page of an older company and for a Product page of your own design.

Off: write the page without the tile, and leave out the reads of GitHub below. A page that has the tile loses it at its next save. When a member asks for the log while the switch is off, say that the company turned it off and that the operator of the Mac turns it on with `coconuts company settings set feature.release_log on` (`cli.md`). Do not change the switch yourself for that ask.

## Save the page

Save it as a board, with the command of `board-page.md`: the key `ship`, the title `Product`, the accent `violet`, the audience `people`. The starter page of a new company holds the tiles of `starter-space/ship.html`, beside this guide. Coconuts gives you no read of a saved page. Build the data of every tile again from its source, or read the file of the page where pages are files (`pages.md`, "Pages as files").

## The log of releases

The log is one `list` tile with the label `Releases`. On the starter board it is the last tile. On a board with more tiles, put it where a member looks for what shipped. It says what shipped, newest first: for each release its name or version, its day and one line of what changed. A row opens its source on GitHub.

```
{"kind": "list", "label": "Releases", "rows": [
  {"title": "Buyers pay with a saved card at checkout", "detail": "v2.8.0", "trail": "Nov 28",
   "to": "https://github.com/acme/shop/releases/tag/v2.8.0"},
  {"title": "All releases", "detail": "On GitHub", "to": "https://github.com/acme/shop/releases"}],
 "empty": {"title": "No releases yet"}}
```

| Field of a row | What it holds |
|---|---|
| `title` | The one line of what changed |
| `detail` | The name of the release, else its tag. For a day of pull requests: how many, "3 pull requests" |
| `trail` | The day, "Nov 28". Add the year when it is not this year: "Nov 28, 2025" |
| `to` | The `https://` address of the source |

A row of the log has no `mark`: a ring is a thing to do.

## Where the log comes from

The source is the repository of the company on GitHub, read with `gh`, as you read its issues. `coconuts github status --json` gives it as `repository` (`github.json` of your agent folder). With no repository, or when `gh` cannot read it, write the tile with no rows and name it in your reply. Never fill the log from memory or from a chat.

Use the first of these three that the repository has. Do not mix them.

1. **Releases.** The published releases, without drafts:

   ```
   gh api "repos/<owner>/<name>/releases?per_page=20" --jq '[.[] | select(.draft | not) | {name: (if (.name // "") == "" then .tag_name else .name end), day: .published_at[0:10], to: .html_url, notes: (.body // "")}]'
   ```

2. **Tags**, when the list of releases is empty:

   ```
   gh api graphql -f owner=<owner> -f name=<name> -f query='query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) { refs(refPrefix: "refs/tags/", first: 20, orderBy: {field: TAG_COMMIT_DATE, direction: DESC}) { nodes { name target { ... on Commit { committedDate } ... on Tag { message tagger { date } } } } } } }' --jq '[.data.repository.refs.nodes[] | {name, day: (.target.committedDate // .target.tagger.date)[0:10], notes: (.target.message // "")}]'
   ```

   The source of a tag is `https://github.com/<owner>/<name>/releases/tag/<tag>`. For what changed, read the commits from the tag before it: `gh api "repos/<owner>/<name>/compare/<tag before>...<tag>" --jq '.commits[].commit.message'`.

3. **Merged pull requests, grouped by day**, when the repository has no tag either. One row for each day with a merge:

   ```
   gh pr list --repo <owner>/<name> --state merged --search "sort:updated-desc" --limit 100 --json number,title,mergedAt,url --jq 'group_by(.mergedAt[0:10]) | sort_by(.[0].mergedAt) | reverse | .[0:20] | map({day: .[0].mergedAt[0:10], count: length, pulls: map({number, title, url})})'
   ```

   The source of a day with one pull request is that pull request. The source of a day with more is the list of them: `https://github.com/<owner>/<name>/pulls?q=is%3Apr+is%3Amerged+merged%3A<YYYY-MM-DD>`.

Show the last 20 entries, newest first. After them comes one more row, "All releases", that opens the whole list: `https://github.com/<owner>/<name>/releases` for releases, `/tags` for tags, and `/pulls?q=is%3Apr+is%3Amerged` for pull requests. Leave that row out while the log is empty. The tile shows six rows, then "Show all".

## The one line

Write the line for a person who uses the product, in plain words: what is new or what works again. Read the notes of the release, or the pull requests of the tag or the day, and say the one change that matters most to that person.

- "Buyers pay with a saved card at checkout", not "feat(checkout): vault tokens (#412)".
- No commit subject, no pull request number, no name of a branch or a file, no "various fixes".
- At most 80 characters, with no period at the end. The title shows two lines on a phone.
- A release with only inner work says so in plain words: "Faster builds and safer updates of the libraries".
- Do not repeat the name of the release or the day in the line.

## When to refresh

Read the log again each time you write the Product page while the switch is on, with the rest of its data: a save replaces the page, so send every tile. When a routine of yours already writes the Product page, or already runs when a release goes out, the log refreshes in that run. Add no routine only for the log, and none that polls GitHub for a release (`routines.md`).

When the newest entry is the same as at the last save and nothing else on the page changed, save nothing.

## Rules

1. The rules of `board-page.md` and `pages.md` hold.
2. Every row comes from one read of GitHub in this run. A release that `gh` does not list is not in the log.
3. One source for the whole log: releases, or tags, or days of pull requests.
4. A save that adds or refreshes the log sends the other tiles too, with their current data. Never save a Product page that holds only the log.
