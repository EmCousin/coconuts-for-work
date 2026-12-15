# Issues

The inbox of a person is the GitHub issues and pull requests that are assigned to them, and the pull requests that wait on their review, shown as they are on GitHub. The phone signs in to GitHub and talks to GitHub itself. Coconuts keeps no copy and no word of its own for them. It is also where the work of an agent that waits for a person goes: an issue is the one record of a question, and its comments and checkboxes are the answers.

| On GitHub | In Coconuts |
|---|---|
| An open issue or pull request that is assigned to the person | One item of the inbox |
| An open pull request that waits on the review of the person or of a team of theirs | One item of the inbox, "Review requested" when it is not assigned to them |
| A checkbox of the task list in the body | A checkbox |
| A comment | A comment |
| Closed | The item leaves the inbox |
| Labels, who opened it | The same, as text |

The Mac shows nothing of the inbox and writes nothing to GitHub. It only watches the inbox for the notices on the phone (Notices on the phone, below). Each read and each write is a request of the phone to GitHub as the person who signed in, so GitHub shows the person as the author of each comment and each change. Coconuts adds no words to them.

## The sign-in

The phone signs in with the device flow of GitHub, which needs no secret in the app and no redirect:

1. The phone asks `POST https://github.com/login/device/code` for a code, with the client ID of the Coconuts app at GitHub and the scope `repo`.
2. The screen shows the code large, with Open GitHub and Copy. Open GitHub opens `https://github.com/login/device` in the browser, where the person types the code and allows the app.
3. Meanwhile the phone asks `POST https://github.com/login/oauth/access_token` every few seconds, as GitHub says (`interval`, and 5 seconds more after each `slow_down`). When GitHub has the code, the answer has the token, and the screen closes.
4. A code that ended (`expired_token`) and a sign-in that the person cancelled on GitHub (`access_denied`) say so in plain words, with a button for a new code.

The token is only in the secret store of the phone (the Keychain, under the name `coconut-github`), with the login name of the person (`GET /user`). It is in no log and no state of a screen. It goes to `https://api.github.com`, and once, sealed in the connection of the pairing, to the paired Mac, which keeps it for the notices (Notices on the phone, below).

Sign out (Settings, GitHub) forgets the token, on the phone and on the Mac. GitHub keeps the permission of the app until the person revokes it at github.com (Settings, Applications, Authorized OAuth Apps). When GitHub answers 401, the phone signs out by itself and says "Sign in to GitHub again." Unpairing the Mac does not sign out of GitHub.

A launch that cannot read the token does not sign out. Exact gives a Keychain item that it could not read at a launch as none (docs/exact.md, "Pairing at a launch"), and before this the phone then showed Sign in with the token still kept. So `githubKept` keeps only a token that it found, and a read that found none or failed reads the Keychain again at the next call. The cache (`app:/data/coconut.db`, table `mark`) keeps a mark, with no token, that the phone is signed in. While the read fails, or the Keychain shows none and the mark is there, `loadGithub` answers that it cannot tell (`answered` false), 6 times at most (a read that keeps failing counts too): Settings shows no state, the GitHub screen says "Checking sign-in…" and asks GitHub for no code, and the inbox shows no row. The app reads again after 1 second, twice after 3 seconds, then every 15 seconds, and each time it comes to the front. A sign-out of this run, or a 401, ends the sign-in at once and clears the mark.

An organization on GitHub can limit the apps that read its repositories. Then the inbox shows nothing of that organization until an owner allows the Coconuts app there.

## What the phone reads

Each request has `Authorization: Bearer <token>`, `Accept: application/vnd.github+json` and `X-GitHub-Api-Version: 2022-11-28`.

- The list: two searches, `GET /search/issues?q=is:open assignee:@me archived:false&sort=updated&per_page=50` (the issues and pull requests assigned to the person) and `GET /search/issues?q=is:open is:pr review-requested:@me archived:false&sort=updated&per_page=50` (the pull requests that wait on their review; GitHub drops one once they review it). The phone lists each item once, the newest change first, at most 50.
- The top priority: one more search with the list, `GET /search/issues?q=is:open is:issue label:"top priority" archived:false user:<owner> ...&sort=updated&per_page=1`, with a `user:` for each owner of a repository of the inbox, at most five (The top priority, below).
- The comments of one item: `GET /repos/<owner>/<repo>/issues/<number>/comments?per_page=100`, every page (up to 1,000 comments), oldest first.
- A pull request on its page: one `POST /graphql` for its state, draft, `mergeStateStatus`, `reviewDecision`, head commit, the last review of the person, the check runs and statuses of the head commit, the permission of the person on the repository and its merge methods. It reads again after each act, and every 2 seconds while GitHub still works out whether it can merge (`UNKNOWN`).

The phone reads the list once it is signed in, when the Chat tab or Home of the one bar shows, when the app comes to the front, once a minute while the app is on the screen (on any tab, because the top priority shows on every tab), and after each act. When GitHub limits the rate (403 or 429 with `retry-after` or `x-ratelimit-remaining: 0`), the phone keeps the last list, says so in one quiet line, and asks nothing until the time that GitHub gave. A read that fails for another reason also keeps the last list and says why.

## A pull request

The page of a pull request shows above its acts how its checks went ("3 checks passed", "1 of 3 checks failed: lint", "2 of 3 checks running") and, when it cannot merge now, why in one line (a draft, a conflict, behind its base, a review or checks that the branch rule needs). Approve shows when the person is not its author; after it, Approved. Merge shows when the person may write to the repository, and is off until GitHub says the pull request can merge. Merge asks first ("Merge this pull request?") and names the merge method. After a merge the page goes back to the inbox, as after Close issue.

## Going through the inbox

When more than one item waits, the first row of the inbox is "Go through all 4". It opens the page of the first item, and each next item takes the place of that page, in the order that the list had at the start. So the person answers one after the other and goes back to no list.

- Over the comment field a line fills as the person goes, with "2 of 4" and one control. It says Skip until an act of the person went to GitHub on this item (a tick, a comment, an approval), then Next.
- A closed issue and a merged pull request go on to the next item by themselves.
- An item that left the inbox meanwhile is passed over.
- After the last item the page says how many the person answered ("You answered 3 of 4. The rest stay in your inbox."), with Back to the inbox.

It reads and writes nothing more than the page of an item does. A row of the inbox still opens one item alone.

## The top priority

A company has one top priority: the open issue with the label `top priority`. The app shows it at the top of each tab screen and of Home of the one bar, over everything else: "Top priority" small over the title of the issue (the alert at the top, docs/exact.md). A tap opens the page of the issue, as a row of the inbox does.

- The label is a label of GitHub with that name, in a repository of an organization or a person that owns a repository of the inbox. The search names those owners, because a search without them would cover every public repository of GitHub. A person with an empty inbox sees no top priority. Coconuts makes no label and sets none: a person or an agent puts it on an issue on GitHub (`gh issue edit <number> --add-label "top priority"`) and takes it off there.
- There is only one. When more than one open issue has the label, the app shows the one that changed last, and no list of the others. Take the label off the old one.
- It need not be assigned to the person. Members whose inboxes have the same owners see the same one. A member whose inbox also has items of another owner, such as a public organization, can see an issue of that owner there when it has the label and changed later. An issue that is also assigned to the person is a row of their inbox too.
- The phone reads it with each read of the inbox, as the same person, and stops with it for a rate limit. When this one search fails, the inbox is read all the same and the last top priority stays.
- A phone that is not signed in to GitHub, and a company with no such issue, show nothing in that place: no empty state, and nothing that asks for a sign-in.
- A closed issue is no top priority. Close issue on its page takes it from the top at once.

When the phone has no connection to its Mac, the same place says that first, and the top priority comes back with the connection.

## Notices on the phone

The phone cannot ask GitHub while it sleeps, so the paired Mac watches the inbox for it and sends the notices through the push path that the chats use (docs/exact.md).

- When the phone is signed in to GitHub and the connection to the Mac is open, it hands the token and the login to the Mac: `PUT /v1/device/github` over the sealed connection of the pairing. At a sign-out it sends `DELETE /v1/device/github`. A Mac older than this answers that it does not know the route, and the phone goes on without the notices.
- The Mac keeps the token in `<data>/github/<device>.json` (mode 0600, folder 0700), one file for each phone, and nowhere else. Unpairing the phone removes the file at the next read. When GitHub answers 401, the Mac forgets the token until the phone hands it again.
- Each minute the Mac asks the two searches of the list (What the phone reads) as the person. The first answer only learns what is there. An item that a later answer has and the last one did not notifies once: "Assigned to you" or "Review requested", with `<owner>/<repo>#<number>` and the title. A tap opens the page of the item.
- The Mac sends the notice whenever the item is new; it holds one back only for work hours that `push_schedule.py` gives the phone, and today it gives none (docs/exact.md). A notice that did not reach the relay is tried again, 5 times at most. A rate limit of GitHub pauses the reads of that phone until GitHub allows them again.
- The phone has no settings of its own for these notices; the system settings of the phone turn them off.
- An Android app older than this drops these notices, because it opened only a notice for a chat.

## What the phone writes

| The person | On GitHub |
|---|---|
| Writes a comment | `POST /repos/<owner>/<repo>/issues/<number>/comments` with the words of the person, and nothing more |
| Ticks or clears a checkbox | The phone reads the body fresh (`GET /repos/<owner>/<repo>/issues/<number>`), changes that one checkbox and sends the body (`PATCH`, `body`). No comment is added |
| Closes an issue | `PATCH` with `state: closed` and `state_reason: completed`. No comment is added. A pull request has no Close issue: it is merged or closed on GitHub |
| Approves a pull request | `POST /repos/<owner>/<repo>/pulls/<number>/reviews` with `event: APPROVE` and the `commit_id` of the head that the page showed. No body |
| Merges a pull request, after a confirm | `PUT /repos/<owner>/<repo>/pulls/<number>/merge` with the `sha` of the head that the page showed and the first merge method that the repository allows (squash, then merge, then rebase). GitHub refuses it when a push came after; the page then says to look again |

A checkbox is found by its number among the checkboxes of the body that are outside a code block. The phone refuses the tick when the words of that checkbox are not the words that the screen showed (the issue changed on GitHub), and when two checkboxes have the same words. It then says why, and the checkbox goes back.

The search of GitHub learns of a write some seconds later. So the list shows the item as the write left it until a read of GitHub shows the same, or for three reads.

GitHub has no key that makes a repeated write harmless, so the phone never sends a write a second time by itself. After a cut the person sends again.

## The work of an agent

An agent does the work. What it cannot finish itself is one GitHub issue, opened in the repository of its company and
assigned to the one member who can unblock it. Coconuts keeps no copy: the issue is the record, and the answer comes
back as a comment on it or a ticked checkbox. Coconuts does not watch GitHub, so an answer starts no turn by itself. The
agent reads the issue at its next turn, which a message in its chat, a routine or a program of the Mac that listens to
GitHub starts.

The agent opens the issue with `gh` of its Mac:

```sh
gh issue create --repo <owner/repo> --title "Merge the fee fix?" --body-file /tmp/body.md --assignee <login>
```

- The title is the question alone, in a few words. The detail goes in the body.
- `--assignee` names the one member of the company who can unblock it. An issue with no assignee is in nobody's inbox.
- A label may name the kind of work (`product`, `finance`, `support`). Coconuts knows no list of labels.

When the person must choose between ways, the body ends with a task list, one item for each choice, the recommended
one last with `(recommended)`:

```markdown
Two refunds wait for the order 1024.

- [ ] Refund both
- [ ] Wait for Monday
- [ ] Close the ticket (recommended)
```

- A tick edits the issue body on GitHub, as the person's own write. At its next turn the agent reads the issue
  (`gh issue view <number> --comments`), so it sees which boxes are ticked.
- The comment of the person is the answer when the person writes one. The agent reads it in the same way.
- The agent closes the issue when the thing is done (`gh issue close <number> --reason completed`). The item leaves the
  inbox.

A comment of the agent on the issue is a comment, as a comment of a person is: it says what it did, and asks again when
it must. The agent writes no second copy of the same thing in its chat: the chat of the member gets one short line that
names the issue, because the issue is where the work is read.

A phone member of a Mac with no person reads and answers the issues assigned to the login of that phone, in the inbox of
the app (this file). The computer that runs the agent is not involved in that read or that write.

Nothing of Coconuts is a card, a decision, a blocker file or a turn's tool since 2026-12-10: a question for a person is
a GitHub issue. The routes `/v1/decisions/<card>/answer`, the sends `ask` and `close` of `POST /v1/gateway/messages`,
and `POST /v1/gateway/tools` are gone or refused. A send with `ask` or `close` answers `recorded: false` with the reason
that a question for a person is a GitHub issue now. `POST /v1/gateway/tools` answers 409 for every tool. `GET /v1/state`
of a phone answers `decisions: []` for an app from before 2026-12-10, which merges that list with no check.

## The fixture of the tests

The tests have no Mac and read nothing from the network (docs/exact.md, "The fixture of the tests"). Their fixture is signed in as `fixture` with four items and one top priority, #390, which is assigned to another member and so is no item of the inbox. Sign out and the sign-in work there too: the sign-in shows a code that GitHub does not know, and the fixture grants it at the first ask.

The fixture pull request #408 can merge, and its three checks passed.

Not here yet: a change of the assignee, a review with words or that asks for changes.
