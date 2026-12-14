# The Status page

The Status page shows the members of a company what is true now and stays true for a while: each alarm that is open and each watch or
queue that someone looks after. It is an ordinary page of the Library that one agent keeps. A member can pin it. It is
not a chat: nobody answers a line, and a line goes away when it ends.

## What goes where

- A person must act (approve, choose, answer): open a GitHub issue assigned to them (the coconut skill, "What an agent does through Coconuts", gives its form). The person reads it in the inbox of the app, which shows the issues assigned to them.
- An alarm that is open, or a watch or queue state that repeats: one line on the Status page. Only a critical alarm
  also opens an issue, for the person who must act on it.
- A finished piece of work, a summary, other news: write it on a page. A company has no chat for everyone.
- Never post the same thing in two places. A line on the Status page is not also an issue.

## The recipe

1. Keep one page with `coconuts page save` (`references/pages.md`): key `status`, title `Status`, format `markdown`. The
   same key replaces the page at each save, so the page is always the whole state, never a log.
2. Rewrite the page when an alarm opens or ends, or when a watched state changes. Do not save when nothing changed.
3. For a watch that has no event of its own, write the routine file `calendar/status-page.md` (`references/routines.md`)
   with the period the watch needs, and the prompt "Update the Status page. Follow references/status-page.md of the
   coconut skill."

## The layout, from top to bottom

1. The lead: one sentence with the count, for example "2 alarms open, 3 queues watched." With nothing open: "Nothing is
   open."
2. `## Open alarms`: one line each, the newest first: what is wrong, since when, how bad, and what happens next, in
   that order. Example: "Webhook retries fill the low queue · since 09:40 · critical · paused until the endpoint
   answers." Leave the section out when no alarm is open.
3. `## Watched`: one line each, the newest change first: the name, its state now, and the time of the last check.
   Example: "Payout queue · 41 jobs waiting · 10:05".
4. Nothing else: no history, no resolved alarms, no greetings. An alarm that ended leaves the page at the next save.

## Words

Write for a phone screen and for a reader who did not see the alarm start. Use the names that the members use for their
systems. Give times in the person's time zone. Do not write secrets, tokens, customer emails or card numbers on the page.
