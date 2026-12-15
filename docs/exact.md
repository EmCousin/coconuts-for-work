# Coconuts on Exact

`exact/` is the core loop of Coconuts (Home, the inbox, a chat, a page and the one bar) rebuilt as an Exact app. It is the first step of moving the
client to Exact, Exact Build and AppDrop. The former Swift app (`ios/` and `mac/`) is deprecated. The Python service
in `backend/` is unchanged.

- Exact: github.com/expo/exact at `88fa1f1818895e776f6268caa9503b89ddf2e97b` (2026-11-25). Build with that value as `exact`.
- Name Coconuts. The iPhone app on TestFlight has the bundle id `com.acme.coconuts`, the id of the Swift iPhone app,
  so it replaces that app for testers. `exact-testflight.yml` gives it that id through `scripts/exact-own-id.sh`. The
  Mac build, a cable build and AppDrop use `com.acme.coconuts.exact`, the id in `app.json`. Never
  `com.acme.coconuts.mac`, the id of the Swift Mac app. Phase 6 below still plans the Exact Mac app as
  `com.acme.coconuts.mac`. That conflicts with this rule and is not settled.
- Data: the Mac's Coconuts once the phone is paired, read through the relay with the tunnel of the Mac (see Live data).
  Before a pairing the app shows only the pairing screen. The tests read `exact/preview.json`, a copy of the preview fixture of the former Swift app,
  and the company Acme of its preview (`exact/team-preview.json`): see "The fixture of the tests".

## What is in it

| File | What |
|---|---|
| `app.contract` | The root: the tab bar with the tabs of the member's layout (pages, and Chat where the layout has it), and the field of the bar above it, Home, the page of an issue, a chat, a page of the Library, All pages, Recent, the detail of the AI spend, the company menu, Settings, the sign-in to GitHub, the bar and its chat, the composer and the menus |
| `parts.contract` | Parts that only draw: the rows of a chat (bubble, quote, sender, the time between groups, New line, photo tile, Library page, background process, notice), the row and the page of an issue, the working line, the alert at the top of a tab screen, the rows of Home and Recent, the chart and the rows of the AI spend, and what the sheets and the screens share (below, "Shared parts") |
| `loader.contract` | The coconut that waits (`CoconutLoader.swift`): three dots that break from the mark into a juggle, a throw that goes wide after 20 seconds and every 30 after, and the still mark that pulses under Reduce Motion |
| `shapes.contract` | The records `app.ts` answers |
| `app.ts` | The data module: the pairing, the connection to the Mac, the Mac's state and its cache, the queue, attachments, and the fixture of the tests |
| `space-layouts.ts` | The layouts of a company as the app reads them from the answer of `GET /v1/arrangement` (The layouts of a company, below): which layout a member has, its tabs as lines of the bar, and the one layout of a Mac of before the layouts; and the members of a company and the view of one of them as the app reads them (What another member sees, below). It has no state and reads no other module, so a script can check it alone |
| `layout-map.ts` | The parts of the screen that a sentence can change, for the one call of the bar (One bar), and the fixture's keyword matcher |
| `tunnel.ts` | The phone's end of the tunnel (`docs/relay-transport.md`): pairing setups and the rendezvous box, Noise IK and IKpsk2 as the initiator, frames, requests as streams side by side |
| `crypto.ts` | X25519 and Poly1305 of TweetNaCl, and SHA-256, HMAC, HKDF and ChaCha20 from their specs, in TypeScript: Exact's `crypto.subtle` has no X25519 and no ChaCha20-Poly1305 |
| `app.forma` | Black and white, not the Swift app's `Theme.swift`, but for the bubble of the person, which is blue as in Messages (the owner, 2026-12-11; see Chat below): the colours without a platform role (the soft black of a control, near white in dark mode, and the ink on it; the blue of the person's bubble and the white on it; the gray bubble; the red of a failure; the three grays of the faces); the contracts name the roles |
| `app.json`, `assets/` | Manifest (iOS, macOS, Android and web hosts, the update channel and its signing key), the app icon, and the charts and pages of the fixture (`assets/fixture`) |

The app opens on the layout that the company gives the member: a tab bar of up to twelve tabs, each a page or Chat, in
the order of the layout, or the one bar (below): Home at the root, no tab bar. The tabs are a setting of the company
(The layouts of a company, below), not app code (the owner, 2026-12-10 and 2026-12-13). The app names no tab: the routes
are twelve slots, `slot1` to `slot12` (`/tab/1` to `/tab/12`), and `chats`. The tab at place n of the layout shows on
`slot<n>` when it is a page and on `chats` when it is Chat, so the slot of Chat's place, and each slot past the last
tab, does not show. A chat, a page, the photos,
All pages, Settings and the page of an issue open on the stack of the tab that shows (`push`). A
swipe right goes back. The layout does not depend on the Mac: a Mac for one person and a Mac for a company show the same
screens.

A page tab is a page that an agent writes, not app code (AGENTS.md, the design rules). Each entry of `tabs` is
`{name, symbol, key}`: the tab shows `name` under the SF Symbol `symbol` (none: the document symbol) and the
page of the Library with the key `key`, as a link `coconut://page/<key>` finds it: the page of
the Library's list with that key, a page of this Mac before a page of a company; else the Mac looks for the key, which
also finds a page that the list leaves out. The page shows in the frame of a page, under the bar of the tab: the
person button at the left, which opens Settings, the name of the tab, and the three dots of the page's menu at the
right. A tab whose page does not exist stays a tab and says "There is no <name> page yet", that an agent writes it as a
page with that key, and that the company sets the tabs. It offers no way to remove the tab: the tabs are the company's
(the owner, 2026-12-13; until then it offered Remove this tab, and AGENTS.md's design rule "A tab that names a missing
page never breaks: it says why, and offers to remove the tab" still says so). A list of the Library that
did not load says why, with Try again. A tap on the tab reads the list again, so a page that an agent just wrote is
there. Only the tab that shows draws its page. The app has no tile, breach row or wait row of its own,
and asks no route of the service for the figures of a business. The `grow` page keeps the native AI spend section when its tab moves or changes name. One section of Finance is native (the owner,
2026-12-12: "add daily hourly etc ai spend with some nuance and tap for more details a la ramp all built right within
near top of finance"): **AI spend**, between the bar of the tab and the page. It is not a part of the page, because
the usage is a record of the agents, which Coconuts keeps (AGENTS.md, the design rules), and the phone reads it from
`GET /v1/team/rooms/<room>/spend` (docs/team-log.md, `backend/coconut/spend.py`). It shows the total of today with the
change against yesterday at this time, the hours of today as bars, the system's segmented choice of Day, Week and
Month, and at most three lines on what drives the spend, chosen by the numbers: the kind of token that 40% or more
paid for; the agent that spent the most (or the chat, in a company with one agent); then the turns with no price, else
a model with half of the spend in a quarter of the turns or fewer, else a chat that pays mostly for cache writes, else
the pace. A tap opens the detail, a screen on the stack of the tab (`/spend`): the total, the change, the pace (a
projection, and it says so), the chart with the period before in gray beside it, the lines, the same turns by agent,
by chat and work, by model and by kind of token, each row with its share as a thin bar, and the dearest turns. A row
of a chat that the person has opens that chat; a turn opens a sheet with what it paid for by kind of token, as the
Cost sheet of a chat, with Open the chat. The chats of the other members are one row, "Private chats of other
members". A turn with no price is counted and said ("3 turns have no price"), never $0, and "An estimate from list
prices." stands once at the foot with the clock that the days follow. The chart is black and white: ink for now, gray
for before. A Mac that has no such route shows no section (`spendOff`, as `usageOff`). The section stands over the
page as a bar does, so its words stop growing a little above their size; the detail grows with the text size. The
chevron of the section and of a row is the letter "›": `symbol:forward-chevron` drew blank in a button of the web
host. In the fixture the spend is a Thursday at 2:36 PM of a company with the agents Juno and Scout
(`fixtureSpend` of `app.ts`), whatever the clock of a test says. The two chats of the company that the spend of the day
names, the group chat "Launch week" and the chat with Juno, take their cost from it (`spendUsage`): the chat shows the
sum and the turns of its row of the spend, and the dearest turn of the row stands under a reply of the chat. So the
chat that a turn of the spend opens shows that turn. The week and the month agree too: the fixture is one set of
made-up turns, in which these two chats began today, so the row of each in the week and in the month is its row of the
day (the same sum and turns, with a smaller share), and the work of Juno outside a chat has the rest. A person, or a
test, follows each range down to a chat and reads the same sum at its top.

### The layouts of a company

The company sets what its people see (the owner, 2026-12-13). A company has a few **layouts** with a name; each is a whole
arrangement of the app: the tabs of the bar in their order, or the one bar. One is the default. A member's only choice
is which of the company's layouts to use. The operator of the Mac sets them with `coconuts company settings`
(`backend/coconut/space_settings.py`, `skills/coconut/references/cli.md`), together with the switches of the
company (below; `release_log` is read by the agent, not the app). View-as, so that a manager knows what the others see, is another pull request.

This amends the entries of 2026-12-09 and 2026-12-10 and pull request 740. Until 2026-12-13 a member had tabs of their
own: up to three page tabs, added and removed with Add to tab bar and Remove from tab bar in the menu of a page (which
said "The tab bar is full. Remove a tab first." at three) and Remove this tab on a tab with no page, in the routes
`slot1` to `slot3`, with Chat fixed as the last tab; and the one bar was the member's switch in Settings, with Show the
tab bar in the plus menu of the bar as the way back. All of that is gone from the app (`setTab`, `setOneBar`,
`changeTab`, `chooseOneBar`), and the service refuses a phone that writes its own `tabs` or `oneBar` (403).

The bar is n tabs, at most 12 (`MAX_TABS` of the service, the twelve slots of the app), in any order, and **Chat is a
tab like the others**: anywhere, under another name and symbol, or not there. A tab is
`{"kind": "page", "name", "symbol", "key"}` or `{"kind": "chat", "name", "symbol"}`; Chat with no symbol has the symbol
of the chats. The service gives no tab bar with no tab.

What the app reads: `space` of the answer of `GET /v1/arrangement` of a phone member (Live data) is
`{layouts, default, layout, by, tabs}`. `layouts` are the layouts in the order of the company, each `{id, name, oneBar,
tabs}`; `default` is the ID of the default; `layout` is the ID of the layout of this member, which the service finds
(the `layout` of the member's file when it names a layout of the company; the layout `one-bar` for a file with the own
`oneBar` of before and no `layout`; else the default). `space-layouts.ts` reads them with care (an entry that is no tab
or no layout is not there; a page shows once; a list where no entry has a `kind` gets Chat last) and gives the view
`Layout` (`shapes.contract`): the lines of the member's bar (`name`, `symbol`, `key` and `kind` apart by a tab), whether
it is the one bar, and the layouts with what each shows in a few words. The app reads no own `tabs` of a member.

A Mac of before the layouts answers `space` as `{tabs}` or null, with no `layouts`. Then the app has one layout and
offers no choice: those page tabs (the starter tabs of `exact/starter-layout.json` for an answer with no valid list, an
empty list for none) and Chat last, and the one bar when the member's own file of version 2 has `oneBar`. The member's
own `tabs` of such a Mac are not read either. On such a Mac a member in the one bar has no way back in this app,
because the switch is gone: the way back comes with the update of the Mac, which gives the layouts.

Choosing: Settings has a section **Layout** with one row for each layout of the company: its name, a quiet line of what
it shows ("Finance, Product, Support, Chat", or "One bar"), and a check on the member's. A company with one layout has no
such section. A tap is one write of `layout` in the member's file (`setLayout`: the Mac's file as it is now, with the
own `tabs` and `oneBar` of before exactly as read, because the Mac refuses a file that changes them). The check and the
bar follow at once (`chooseLayout`, `wants`); a write that fails puts them back, and the foot of the section says why
(the line of the bar too, for a person who left Settings). The one bar is one of the layouts, so Settings, from the
company menu of Home, is also the way back from it.

When a new company gets its own agent, setup creates Finance, Product, Support and Marketing pages and adds their tabs before Chat (`tabs` of `exact/starter-layout.json`; Marketing since 2026-12-14, the owner: "we should invest more in that"). A company of before keeps its tabs: a layout that exists takes precedence, a tab with no page is not added, and a Mac or a company of before the layouts has the three tabs of `legacyTabs` of the same file.
Each page uses the shared board template and a layout from `skills/coconut/references/starter-space/`. Metrics start without values and lists start empty. An existing layout takes precedence.
The Product page has a log of releases by default (the owner, 2026-12-13): the starter board ends with the list
Releases, which says "No releases yet" until the agent fills it. The agent reads the log from the repository of the
company on GitHub with `gh`: its releases, else its tags, else its merged pull requests by day, the last 20, newest
first, each with one line of what changed and a link to its source (`skills/coconut/references/product-page.md`). It
reads the log again when it writes the page. No code of the app or the service reads GitHub for it, and no clock
runs it. Setup never rewrites a page that is there, so an older company gets the log when its agent, with the skill of
this version, next writes its Product page.
Setup skips a tab when a private or expired page already uses its key.

The phone keeps the bar that it showed last (`tabsKept`, the lines with Chat among them, `oneBarKept` and `keptAs`,
kept with `persist`), so a start without the Mac shows the same bar; it keeps no list of the layouts, so Settings has
the section only after a read. A phone that kept none shows the launch ground until the first read of
the layout ends or fails; after a read that failed, only Chat. A phone that a version of before the layouts left kept
the page tabs alone: until the first read it shows them with Chat last (`keptAs` is 0), and the one bar as its file
says. A phone with no pairing forgets them. A label of more
than 10 characters is cut with "…" (iOS and the Mac), because UIKit gives a long label a wider tab. The name in the file stays whole.

More than five tabs: on an iPhone UIKit's tab bar shows four tabs and More, a list of the rest (the Exact host follows
More: `NavigationTabsIOS.swift`). The app does not cap or drop tabs for that. On the web a bar with more tabs
than its width holds scrolls sideways (`overflow-x` of the tab list), so no label lies over another: six tabs fit
390 points, and twelve scroll. In the bar that the window of a Mac draws (`MacTab`) the tabs share the width and a
label that has no room ends in "…". The Chat tab is written once, between the page tabs before and after it, with its
symbol as a literal when the layout names none: the web draws it as the platform's tab item only then.

A layout that changes the page of a place starts that place again at its root (`rootSlots`), but never under a person
who reads below the root there. A tab that the layout no longer has (a page tab, or Chat) goes to the first tab of the
layout once the person is at its root (`keepTab`, `tabGone`).

A layout with no Chat tab: a chat still opens on the stack of the tab that shows (a notification, a link, a found
chat, the toast of a chat that Send started). Settings has a row **Chats** that opens Recent, only in such a layout.
The link of the widget opens Recent there too; a link to `/chats` goes to the first tab. The count of unread chats has
no tab to sit on, so two places have it (the owner's call, 2026-12-14):

- the row Chats, as a gray number at its right (`settings-chats-unread`);
- the button of the person at the leading edge of the bar of each tab (`slot<n>-settings`, `slot<n>-unread`). While a
  chat is unread its face is the count in white on the ink, in a round box 28 points high, and VoiceOver reads
  "Settings, 3 unread". It is the one-part badge of a bar item in Exact: the bar of an iPhone takes a symbol, a text or
  such a box as the face of an item and has no item with a symbol and a count beside it (the build refuses one,
  `lower-header-item`), so the count stands in the place of the person until each chat is read. The box writes no
  font size, so its type is the bar's and follows the text size as the bar does. A layout with Chat has the count on
  its tab, and the button there is always the person: the count is never said twice.

Recent is the list of the chats in such a layout, so it has the inbox of GitHub over the chats, as the list of Chat has
it (`recentInbox`; Inbox, below): the row of the sign-in or the reason of a failed read, Go through all, and the rows
of the issues and pull requests, then the chats, as one list. They are the parts of the list of Chat (`InboxNote` and
`InboxItems` of `parts.contract`), not a second list. With the band of opened pages over them, the inbox has the
title "Inbox" as the chats have "Chats". With no chat and an item in the inbox, Recent has the inbox and no "No chats
yet". The inbox is read again while Recent shows there, as on Chat. In a layout with Chat, and with the one bar,
Recent is as before: Chat and Home have the inbox.

The three switches of the company (`settings.features` of `GET /v1/team/rooms/<company>/settings`, `loadSpaceSettings`;
the phone keeps the parts that are off in `spaceOff`): `ai_spend` off shows no AI spend on Finance and reads none;
`group_chats` off shows no New chat in the bar of Chat and no group chat in the list, in Recent or in a search;
`chat_costs` off shows no cost under a reply and none in the bar of a chat. A Mac without the route has none off.

In the fixture the layouts of the company are `layout` of `team-preview.json`, with four layouts: Default (Finance, Product and
Support with the keys `grow`, `ship` and `support`, then Chat), Support desk (six tabs, with Chat third under the name
"Our chats"), No chat (the three page tabs alone) and One bar. A test chooses one with
`stored arrangementJson "{\"layout\":\"<id>\"}"`. The pages of Finance, Product and Support are `assets/fixture/pages/preview-grow.html`,
`preview-support.html` and `preview-ship.html`: boards of the coconut guide (`skills/coconut/references/board.html`) with
made-up figures, which `scripts/fixture_boards.py` bakes together with Revenue by category, so that the figures of the
four pages agree. The Product page of the fixture has the log of releases of a repository that does not exist,
`acme/shop`. The same script writes the three boards as the sample pages of the review Mac (`review/pages`,
[review-instance.md](review-instance.md)), so App Review sees the pages of the screenshots. The fixture's Weekly summary
has no key, so it cannot be a tab.

### What another member sees

Each member of a company can see what another member of it sees (the owner, 2026-12-13: "being able to see what others see
to know. since if you don't know, hard to have empathy and manage well", and "anyone can see anyone else's, managing up
is more impt than managing down"). It is a view: it reads and writes nothing.

Where the eye is. Settings has a section **People** under Layout (`settings-members`; it is no row to the page People
and agents, which stays a page of All pages), with one row for each other member of the company: the
name, a quiet line with the layout of the member ("Support desk · chosen", "Default · the company’s default",
"Support desk · set by the company" where the operator of the Mac placed the member on it, `by: "company"`, or
the name alone for the one bar of before the layouts and for a `by` that this app does not know), then how many pages
the member pinned (" · 2 pins"; nothing for none, and for a Mac of before 2026-12-14, which gives a phone no pins),
and an eye at the right (`symbol:icon.eye`, the eye of Recent on
Home, which Settings does not show). The row and its eye open the view. The foot of the section says who looked at the
view of the person last ("Leo looked at your view 2 hr ago") and that each member can see what another sees. The list
is `GET /v1/team/rooms/<company>/prefs` and the line of the foot the first entry of `GET /v1/team/rooms/<company>/view-as`
(`loadPeople`). The Mac lists the reader too: the app leaves out the member whose ID the rooms of the Mac name as the
reader's (`member`), or whose name they do (`member_name`) where a Mac names no ID. A Mac from before these routes
refuses them, and so does a read that fails: then Settings has no such section. A company with no other member has none.

The screen (route `view`, `/view/<member ID>`, on the stack over Settings). A tap on the eye sends the start (`POST
/v1/team/rooms/<company>/view-as` with the member), which the Mac writes as one line of its log, then reads the view
(`GET /v1/team/rooms/<company>/view-as/<member>`): both in `viewMember`, one answer for each tap. At the top, always, is
the banner **Viewing as \<name\>** with **Done**, which goes back to Settings. Under it:

- quiet lines: the layout and where it comes from ("Layout: Support desk, chosen by Maya", "the company’s default",
  "set by the company", "from before the layouts" for the one bar of before, `by: "one_bar"`, and the name alone for
  a `by` that this app does not know), the text size when it is not normal, and the pinned pages of the member;
- what the tab that shows has. A page tab shows its page as the app shows a page (`openPage`, in a file of its own,
  `viewFile`, so the page of the person's own tab stays as it is): a page of a company is the same for each member. The
  Chat tab, and Home of a member on the one bar, list the chats of the member, the newest first: a group chat that
  the viewer is in too by its name, and each other chat as a row "Private chat" with a lock and its time. Home also
  lists the pinned pages of the member first;
- at the foot the bar of the member, drawn by this screen: the tabs of the layout in their order with their names and
  symbols, or "Home · One bar" for a member on the one bar. A tap on a tab shows it here. The tab bar of the person
  is hidden under the view (`barHidden`), so the screen never shows two bars.

What a view never shows: the name, the agent, the members or a word of a private chat (`space-layouts.ts` drops the
name of a chat that the Mac marks `private`, whatever the answer has), the messages of any chat, the notifications
and the colors of the member. What it never does: the frame of the page takes no message (`message` is not set), so a
link of the page that asks or acts sends nothing; no row of a chat opens, also not the shared one; the screen has no
field of the bar, no composer and no menu. The app does not become the other member: the layout, the tabs and the
chats of the person stay as they are under the view.

When the Mac refuses the start or the view (403 from another company, 404 for a member that left, 409 for a view with no
start in the last hour), the screen says why in one line, in the Mac's words, with Done. A view on the stack after a
relaunch has no answer: "This view has ended. Open it again from Settings."

What the list gives a phone, and what not (the owner's calls of 2026-12-14). The pins of each member are in it, since
a view shows them. The notification settings are not: they are a person's own quiet hours, and only the operator
reads them (`coconuts member prefs`). The operator may place a member on a layout (`coconuts member layout`), and the
list and the view then say "set by the company". An app from before that value (2026-12-14) words such a member "from
before the layouts" until it takes its update: a phone names no version on these routes, so the Mac cannot answer an
older app another value. The private chats of a member stay closed in a view: the switch for them is a constant of
`backend/coconut/view_as.py`, which no settings file and no command sets.

The log. Each start is one line of `<data>/spaces/<company ID>/view-as.log` of the Mac (the time, the viewer and the
member; `backend/coconut/view_as.py`), which the operator reads with `coconuts member views` and the member in the foot
of People. The app keeps no log of its own.

In the fixture (`members` and `views` of `team-preview.json`): Maya chose Support desk, with the bigger text and
Revenue by category pinned, and has the group chat "Launch week" (the person is in it) and two private chats; Leo has
the default; Ines has the one bar, Revenue this week pinned and two private chats; Leo looked at the view of the person
two hours before the launch.

The eye of a layout. Each row of Layout in Settings has an eye at its right (`settings-layout-<id>-eye`): a preview of
that layout before the member chooses it. The row itself still chooses. The preview is the screen of a view
(`/view/layout:<id>`) with the banner **Previewing \<name of the layout\>** and Done, one quiet line ("Your pages and
chats in this layout. Nothing changes until you choose it."), the bar of the layout in its order, the page of each
page tab, and on Chat (or Home of the one bar) the person's own chats by their names, with the pinned pages first on
Home. The app makes it from what the phone has (`previewSeen` of `app.contract`: the layouts of the last read, the
list of the Library and the chats), so it asks the Mac nothing, the Mac logs no view, and nothing is written. As in a
view, no row opens and the screen has no field. A preview on the stack after a start with no read of the layouts says
that the view has ended.

Chat shows the chats in one level of sections, Working (the agent runs a turn), Unread and Chats, newest first, with
the rows of Recent; a section with no chat shows no title. Its tab counts the unread chats. No other tab has a badge. Its title and its tab have the name that the layout gives Chat.

The tab bar and the one bar have one field, the field of the bar (`AskBar`, One bar below). With the tab bar it floats over the tab
bar on each tab, on an open page and on All pages, and rises with the keys. It is the same field: the plus (Photo
library, Attach file), the search, Send by the way of the bar (`barAsk`: the words start a new chat with the agent of
the bar, and the field stays open and empty for the next chat, with the toast of the new chat over it; its Open opens
the chat), the line of the bar, and the page chip on a screen that shows a page. Settings and the page of an issue
have no field. The tab bar hides under a chat, the photos, a file and the page of an issue. Until 2026-12-10 the tab
layout had Ask, a button in UIKit's tab bar accessory that opened a field with no plus and no search in a sheet
(`tell-sheet`); it is gone.
On Android, the keyboard covers the page. The field stays above the keyboard.

One bar is a layout of the company, chosen in the section Layout of Settings, where another layout is the way back (The
layouts of a company, above). With the tab bar, Settings has a row All pages, and in a layout with no Chat tab a row
Chats.

Recent shows the pages that the person opened on this phone, newest first, as a band of tiles that scrolls sideways
under "Pages", and then the chats under "Chats" (One bar). With no page opened, the band and both
titles are absent. A swipe to the left on a chat row shows the word Delete in white on red (`SwipeDelete`, the long form of the swipe, because
the native `delete=` draws a round icon button and the grey cell chrome of a native list); a swipe past half the row, or a press on
the word, deletes at once (the Mac takes it after; a refusal brings the row back and says why, "At once"), and the row slides out to the right in 0.3 s while the rows below close the gap. The phone keeps the order of opening (`pagesOpened`, a persisted state). Half a second after the file
of an open page loads, the frame takes a picture of the first screen of the page (`captureScreenshot` to
`app:/data/pictures/<id>-<theme>.png`, `pagesPictured`), and the tile draws it small. A tile is its picture with a hairline outline of 0.5 point on the margin: no fill, no shadow. A tile draws only the picture
of the theme that the screen shows; a page with no such picture shows its title in its tile. A picture keeps the text
size it was taken in, until the page opens again at its top. The section titles start at the screen margin, as the
title, the band and the list do. Each row
of a chat is as high as two lines of its preview. Chats older than the 20 newest need a route of the
service that does not exist yet. A row has no face (the owner, 2026-12-04). An unread row has a dot of 9 points in
the tint, centred on the line of the name, in a margin of 24 points; read and unread rows share one text edge. A company has no
chat of people: people write to people in Messages (the owner, 2026-12-03), so there is no Team chat, no direct chat
of two people, no named chat and no notice board here.

The layout. The person's options are one file of their own: `layout.json` in the folder of the Coconut agent
(`backend/coconut/arrangement.py`; while it is missing Coconuts reads the older `arrangement.json`, which it never moves
or deletes), read with `GET /v1/arrangement` and written whole with `PUT /v1/arrangement` (the routes keep their old
name and answer, byte for byte, as older apps and Macs call them). The app reads `text`, the text size, and `layout`, the ID of the layout of the company that the member chose (above), and keeps the other fields of the Mac's file as they are: each write sends the whole file as the Mac last gave it, with the one field changed. The own `tabs` and `oneBar` of before 2026-12-13 stay in the file: the app changes neither and reads no own `tabs`, and `oneBar` counts only in a file with `"version": 2` and no `layout` (for the service, which then gives the layout `one-bar`, and on a Mac of before the layouts). The Mac of a member of a company also reads `pins` of the member's file (Pin and Unpin of a page). The answer of `GET /v1/arrangement` of a phone member has one more field, `space`: the layouts of the company, the ID of the default and of this member's layout, and for an app of before the layouts the page tabs of that layout as `tabs` (team_phone_files.py, space_settings.py); a Mac of before the layouts gives only those tab names, symbols and keys, or null. `arrangement` is as before, so an older app works. A PUT changes only the member file. The phone sends the member settings it read. If another save changed them, the service returns 409. An
older file with `opens`, `preset`, `tabs` whose entries have no `key` (the tab layout before 2026-12-04), or a `oneBar` without `"version": 2` loads with no fault: those fields do nothing, and the app shows the tab bar. The app reads the file each round of the connection and keeps a copy
(`arrangementJson`, kept with `persist`). The fixture, a read that fails and a company without the ability
`layout` keep the layout on the phone. The file is the place for the app's options (the owner, 2026-12-02: "Basically app needs to be like
tiktok tons of flags and then things can be dynamically changed OTA easily and per user etc"): a new option is a field
with a default there, not a release.

What the company has (2026-12-05). The app holds no mode. The Mac sends `has` in the answer of `GET /v1/state`, and the
name that the company button shows in `space_name` (empty: the name of the paired Mac). The app reads no value of `has`:
the one service sends all true but `main_agent` (`Service.has`), so the app always uses the layout file, Deleted
chats, the work hours and All pages, and shows the main agent only in the fixture of the tests. The layout file of a member is
`<data>/members/<member>/layout.json` on that Mac, and the notifications have only the pause and Agents (`people`,
`github` and `mail` are null; team_phone_push.py).

The company button (the owner, 2026-12-04: "<company> > personal | settings"). A toolbar row at the top right of Home
holds a glass capsule with the name of the company and a small chevron (`spaceName`):
the name that the company gives (`space_name` of `GET /v1/state`), else the name of the paired Mac
(`macName` of the pairing), else "Your Mac". The right is the place of an account in Health; the left of iOS is for
Back. A long name ends in an ellipsis at 12.5 rem. A tap opens a native menu under it, with no title and no icons: the
present company with a checkmark, a divider, and Settings. There is no "Add a company" (the owner hid it, 2026-12-04): the
phone keeps one pairing, and the state of the app, its cache and its files are not kept per Mac, so a second Mac is
not a small change. The row is 54 points high under the 8-point lead of the list, so "Inbox" is as far under the capsule as "Recent" is under its Back.

Settings: the company menu opens it on the stack (`/settings`). It replaces the You page (2026-12-04). It shows only what
works for this phone: the paired Mac and whether the app reads it now, the permission of notifications when iOS has not given it, and the build line on one line ("0.1.0 (1) · update 0": the update number names the
content, so there is no content stamp). It also shows Deleted chats, as they have no other place, and the main agent in the fixture of the tests. A deleted chat with an agent of a company comes from the
list of its chats (`GET .../threads?archived=include`, each with `archived: true`); a Mac that ignores the query lists
none, and the phone keeps the chats that it deleted itself.
The main agent is a pop-up of the person's agents; the choice stays on this phone (`mainPick`, kept with `persist`),
and the bar talks to it when the Mac has no company. People and agents and Spend are not rows: they are pages, and All
pages opens them. There is no text size row: a sentence in the bar changes the size.
A page shows its own large title (34 pt, in the weight of the page kit) and the bar has no title; once that title has
scrolled under the bar, the bar names the page, as Health does (2026-12-02). The change is instant: Exact sets the
UIKit title with no animation. A page whose Mac never says (an older Mac) names itself in the bar only when a link of
another page pushed it.
Notifications have no settings in the app (the owner, 2026-12-09: "remove notification settings from coconut. that is
managed at OS level these days"). Settings offers "Turn on notifications" while the system can still ask,
"Enable notifications" to open system settings after a no, and a line when notifications do not reach this phone,
with Try again. The Mac sends every notification: `notifies` of `notification_settings.py` is always true, and
`of_device` of `push_schedule.py` gives every device the schedule with no work hours. A pause, a choice of what
notifies and the work hours that an older app saved stay stored and do nothing; the routes
(`PUT /v1/settings/notifications`, `schedule` of `PUT /v1/device/push`) still answer an older app. Focus and the
app's notification settings of iOS do the rest. There is no second pairing
yet. The last row of a paired phone, "Unpair this iPhone", asks once, sends `DELETE /v1/device/push` to the Mac and
`DELETE /v1/routes/<route>` with the manage token to the relay (it waits at most 2 seconds for both and ignores a
failure), and then forgets the pairing as a revoked phone does: the phone shows a new code. A phone that forgets its
pairing, also a revoked one, asks the relay to erase its registration and forgets its routing key and App Attest key, so
a new pairing makes a new route (`dropRoute` in `exact/push.ts`). The relay then keeps only the hashes of the route's
two tokens and answers a send 410. It erases a registration that sent nothing for 180 days by itself, and the phone
asks for a new route when its route is 30 days old. The Mac keeps its row of the phone, but the phone no longer has the key. The person's own name and face are not in the Mac's state, so the sheet shows the Mac.

A tap on a notification opens the place it names. Exact's host reads one key of the payload, the top-level `navigate`,
and opens it as a location (warm through `goTo`, cold as the launch location). The Mac adds it to each notification of
one item: `/chat/<id>?from=push` with the chat ID of `app.ts` (`push_relay.chat_location`), and `device=<id>` of the
pairing. A Mac before 2026-12-07 also added `row=<message>` for a reply of an agent, which the app still reads to show
that row. A Mac before 2026-12-10 also added `card=<id>` for a question to the person: the app does not read it, so
that notification opens its chat at its end. An agent chat is the agent ID (`bot_id`), a chat with a company
agent `dm-t-<room>-<entry>`, and `-<thread>` for a further chat with it. A named or inbox chat, a notice,
GitHub and Gmail have no screen here, so they open the app only. An older Mac (before badb3497) still sends the Team
chat `team-<room>` or a chat of two people `dm-<room>-<member>`: the chat goes back at once (`goneChat`). With `from=push` on top, once the chat has loaded, `tapFocus` shows the row and `tapRead`
marks the chat read, as `openAt` and `openChat` do.

A Mac with a relay route seals the whole payload, `navigate` too, and the relay sends a fixed text with it
(`relay/src/apns.js`). The notification service opens it with the key that the
app keeps as `coconut-push` (`push.ts`: the X25519 key, the Mac's sender key and the device ID) and shows the real
title and text. The device ID must also be the one of `coconut-pairing`, so after the pairing ends nothing opens. The
opened payload takes the place of the relay's, so a tap opens its `navigate`. The extension sets no badge, because the
app clears none yet. The extension reads the app's Keychain
items (service the app's bundle ID, accounts `coconut-push` and `coconut-pairing`). The
pinned Exact gives the extension the app's Keychain group only when the app has one, that is with widgets or a Live
Activity. The app has neither (below), so the patch `.github/exact-patches/notification-service-keychain-group.patch`
gives the extension the app's application identifier, `<prefix>.<bundle id>`, as its Keychain group. The app keeps
its items in that group, because it is the app's default group. A build with no team prefix gets no group from the
patch. The App Store profile of `com.acme.coconuts.notifications` must allow Keychain Sharing (`<prefix>.*`), or
Exact refuses the build. Each time the app gains or loses the App Group, its files and kept states change place, and
the pinned Exact moves nothing: the cache of the Mac's state (`coconut.db`) and the kept states (`mainPick`,
`arrangementJson`) start empty or as an older binary left them, and the Mac fills the cache again.
A binary without the extension (one from before it, or a build with `--extensions none`) shows the fixed text, and a
tap opens the app where it was. The Mac puts the device ID in `navigate` (`device`, `push.py`): after a new pairing, a
tap on a notification of the old one opens no chat and marks nothing read (`tapOld` in `app.contract`). A Mac from
before that sends no `device`, and its tap opens the chat as before. An AppDrop copy gets no push from the
Coconuts server. A build for your own phone gets
no relay route, so the Mac sends it nothing: a Mac no longer sends to Apple itself. The
extension's sources are part of the compatibility id of iOS (Exact's `bake/src/compat.rs`, `notificationService`), so
its folder and each edit of it need a new binary: `push` reaches no binary from before it.
A change of any byte in `exact/notification-service/`, a comment too, needs a new TestFlight binary before a push
can reach phones.

The pinned Exact refuses a Mac build of an app with `modules/apple/notification-service`, also with `--extensions
none`. So the source is `exact/notification-service/`, which Exact does not read, and `exact/exact.mjs` copies it to
`modules/apple/notification-service` (ignored by git) afresh for each command, unless the verb is `mac` or `release` or
the host is `mac` or `macos`, which remove the copy. Do not run an iPhone build and a Mac build of one checkout at the
same time: the Mac command removes the copy that the iPhone build reads. `push --watch` copies the Swift files once,
at its start: after an edit of them, start it again. `exact-updates.yml` builds and pushes through `exact.mjs`, so it gets the extension; `exact-mac.yml` calls
Exact's `release` on a fresh checkout, where the copy is absent. `bun exact.mjs update` writes `exact.mjs` again: put
these lines back after it, or iOS builds lose the extension (and get a new compatibility id).

The app has no widget until the pinned Exact keeps no file lock in the App Group. An app with a widget gets an App
Group, Exact keeps the app's stores there, and one store holds a file lock for the life of the process. iOS then
ends the app at each suspension (`RUNNINGBOARD 0xdead10cc`). A widget with a count was in `app.json` `widgets` until
that fault. Its component (now `InboxCount`) and its resource (now `inboxShared`) stay. Its refresh is removed,
because the type check of `app.ts` refuses a source that no widget names. To add the widget again, put back the
`widgets` entry of commit d2b00837 and the refresh of commit 28445716, with the names of today. The text below says how it works then.

The widget (`InboxCount` in `app.contract`) is for the Lock Screen
(`accessoryRectangular`): the title Inbox and the count of the issues of the inbox. The resource `inboxShared` writes the
number of the issues (`issues.items`) to the kept value `coconut-needs-you` once they have loaded (an unpaired phone writes 0), and
the widget's refresh reads it. The kept value keeps its first name, because the grants of `app.ts` name it and a new grant is a new binary. It is a kept value, not a file, because only a write of a kept value makes
Exact reload the widget. iOS holds back a second reload while the app is in front, so the widget shows the new count
when the person leaves the app (seen in the simulator). A tap opens Home (`/?from=widget`, `goTo`). The Mac
keeps only the home screen families, so the Mac app has no widget and no App Group. A home screen size
(`systemSmall`) would give the Mac app a widget too, and with it an App Group and its files in a new place.

Chat. The rows of `TranscriptMessageRow`, in the order and with the rules of `TranscriptPresentation`: a message with
Markdown, a photo, a file, a page of the Library, a background process of the harness that ended and an activity
line, laid out as Messages (the owner, 2026-11-30 and 2026-12-04: "more like imessage"): the bubble of the person
is on the right and blue with white words, as in Messages (the owner, 2026-12-11: "make the bubbles more human and not
black maybe blue?"). The decision: the person's own bubbles are blue, as in Messages; everything else stays black and
white. So this blue is on no control, no link of the app and no other surface, and the black and white of 2026-11-30
(`app.forma`) stands for the rest. The color that a person gives a chat (Color in its three dots, `colorInk` in
`parts.contract`) is that person's mark of the chat and has four values of its own; its Blue is not this blue. The blue is #0070f0 in light mode, the blue of Messages (#007aff) a shade deeper,
so that white words in body regular have 4.6:1 (on #007aff they have 4.0:1, under the 4.5:1 that `verify` asks of the
words of a message), and in dark mode the deeper #0a6fe0 of a large fill (Dark mode, below; 4.8:1), not the bright
blue of iOS, which glares as a slab on the near black ground (`bubbleFill`, `onBubble`). It is written out and is not the role
`-exact-system-blue`: that role is the blue of words, lighter than these two in both modes (#0088ff and #0091ff on
iOS 26, white at 3.5:1 and 3.2:1), and in dark mode under Increase Contrast lighter still (#5cb8ff in Apple's table,
white at 2.2:1). Under Increase Contrast the bubble is one deeper blue instead, #0040dd in both modes, where white
words have 7.6:1 (`sharp`, from `prefersContrast` of the viewport). In
the bubble, a link is the white of the words around it, underlined, on every host (the owner, 2026-12-11: "fix contrast
issues with links inside bubble"). The reader drew it in each host's link colour: the browser's blue on the web, the
tint with no underline on an iPhone, and that blue on the blue fill has no contrast. So a paragraph whose only Markdown
is bold, `[words](https://…)` links and bare web addresses comes as runs (`Run.href`), and `ParaText` writes the
colour and the underline of each link run itself; a paragraph with any other Markdown still goes to the reader. The
bar of a quote and inline code are white, a code block is a darker well (`bubbleWell`) and the hairlines of a table
are white (`bubbleHair`). The shape is the
owner's reference picture of the same day ("rounded and padding and margin like so. and line height and font size"),
measured: round at 20 on every corner, so no bubble has the small corner of a tail; the words 10 points from its top
and its foot and 15 from its sides; body size with lines 1.5 times the size apart (25.5 points at the default size); at
most 79% of the width between the margins (283 points of a 402 point screen, as the long message of the picture
is); and 20 points from the right edge of the screen. The copy that a long press
lifts is the same bubble. The agent's words have no bubble (the owner, 2026-12-04: "a more
editorial feel with richer formatting"): plain text on the ground at the full width between the margins, as the
chat of Home shows them, with the same part (`Bubble`). The person's bubbles of a group sit 6 points apart, and a bubble sits 16 points
under the agent's words; an agent's row stands 12 points under its own row and 20 under the person's, so a short first
message and the long one read as one text. In a group chat a row names its writer, and it stands 20 points under the
row of another writer, so the name reads as the start of a message (the design audit of 2026-12-13). Each company is the same wherever it comes: the foot of a row depends on
the row after it (`tail`) and its head on the row before it (`follows`). Rows are 24 points from the edges; a row of the
person ends 20 points from the right edge, as the bubble of the reference does. A code
block shows as a page shows it: a quiet surface round at 10 that scrolls sideways; a code line never wraps. A table
(GitHub's form) has no box: a 13 gray header, a hairline above each row, and each column as wide as its longest cell (72
to 200 points, `Cell.w`); a short table shares out what it lacks of 330 points among its columns, `Cells.span` is the width of its columns, and its rows are as wide as the text, so the hairlines end at its right edge. A table that is wider than the screen scrolls sideways to the
screen edge, so the next column shows cut at the edge; a long cell wraps in its column and a row is as high as its
tallest cell. The fixture's Juno chat holds one. A small
gray time in the middle opens a group, with the day on the first row of each day (`DayPill`) and the time alone
after a quiet hour; no row has a time under it. The ground covers the header and its "working" line, then fades out
over 12 points, so the first line under it reads in full; UIKit's own edge effect is hidden on the transcript. In a chat with an agent of a company, the agent's typing sign is three small dots at the text
margin that pulse one after another, with no bubble (`TypingDots`; still under Reduce Motion), the last row of the chat, and "working" shows under the name in
the header. The sign stays between the agent's short first message and the long one that follows, and each message
comes in above it. The sign comes from `typing` of the service's `bot_directs` (the seconds left of the sign) through
the update `team_typing_changed`, and shows in the agent's chat with the newest message.
In an agent chat of the Mac, the working line is a gray bubble on the agent's side: Thinking, Working or Writing and the
time of its newest step to the second, with no model, count or command (the owner, 2026-11-30: "get rid of this
jargon"; every tool step is Working). While the
agent writes, a small coconut juggles before the phase (`BotStatusRow`), except under Reduce Motion. The chat has no
bar of UIKit (`navigationBar="none"`): Back, what the chat cost and the three dots float over the messages as glass
controls, and only a group chat shows a name, in a capsule between them (Type and grid, below). The New line goes above the first row of an agent
that came since the person last read the chat, at the read mark that the chat opened with (`UnreadMark`). The
person's own rows never take it, and the words that the person writes after the mark read the chat, so no row after
them takes it either. A message between
agents names its sender and the others (`Juno → Coconut`), a message of the person names the agents it went to, and
an answer quotes the message or the page that it answers (`MessageQuote`). A long press on a message lifts it in place, as Messages does
(its frame, read with `frame(id)` at the press; the group moves only to stay on the screen): the screen blurs and
dims so nothing behind reads, the reactions sit above it in one glass capsule (👍 👎 ❤️ 😄 🎉 👀, the same order each time; a
chosen one is marked and a second tap takes it back) and its actions sit under it in one glass menu with no title
(Reply, on a message that takes a reaction; Copy; and Edit and Delete on a message that a task holds). The copy of the
message starts where the pressed bubble stood (1.048 from its middle) and grows to 1.095 from its outer edge in one
240 ms ease-out (scale and a move of 4.75% of its width, origin in the middle, so Core Animation runs it); the blur,
the dim, the reactions and the menu fade in over 200 ms; Reduce Motion plays none of it. It is the app's own overlay: UIKit adds "Ask Siri" to every
native context menu on a device, and the contract cannot remove it. Reply in its menu quotes it above the field with a cancel (`chat-reply`), and the message sent next answers it: `reply_to_message_id`
in an agent chat, `reply_to` in a chat with an agent of a company. In a chat with an agent of a company a long press on a row of photos replies to it, the quote of a
reply shows the first photo of the message that it answers (or "Photo" or the name of its file when that message has no words), and a tap on a quote brings that message to the middle of the screen.
The reply that the agent writes now shows as the last row of the chat (`drafts=1` of the updates) until the whole message takes its place; it takes no reply and no reaction.
The switch Streaming in Settings (on by default, kept by each app) turns this off: then the app asks for no drafts and shows whole messages only. A drag to the right on a message does nothing, so the swipe back works from anywhere on a chat. A drag of the whole chat to the left shows the short time of each message at the right edge, as
Messages: the rows follow with a resistance that settles near 56 points, the times fade in by the square of their
travel, and the rows spring back when let go (150/24.5/1, Expo's chat-demo). Sending plays a light tap; a whole
message from another side that comes into the open chat plays a soft one, not each streamed piece, not one this
person sent from another device, not in the background nor for 3 seconds after the app comes back. A reaction shows as a small capsule on the top corner of the bubble that
faces the middle, as a tapback of Messages, and a tap on it removes it. In a chat of the fixture's agents it stays in
memory. A chat with an agent of a company takes the six reactions of the service, one for the person (`PUT <chat>/messages/<entry>/reaction`). Photos are described below
(Photos). Ask and chat share a plain plus inside the leading edge of the field. The plus and Send each sit in a 48-point square. The single-line field has 24-point corners.
As the text grows, both controls stay centered on the last line. Send uses
the system's prominent glass button in the accent (soft black in light, near white in dark), and Stop, while the agent
works and the field is empty, is the same button. Over the bright blue of the chart of the fixture the placeholder has 2.5:1 in
light mode until the glass turns dark (then 4.0:1), and 4.5:1 in dark; typed words keep 6.5:1 or more (metrics.md).
 The field's bottom sits 16 points above the keyboard and 9 above the home indicator, as in Messages
(measured on 2026-11-30: the field ends at 523 points and the keyboard starts at 539.5 in both apps). Send, and Stop while the agent works (`sendControls`), sit inside the field at its right edge. The plus
opens Attach file, Photo library, Model and Effort. Model lists the models of the Mac by name and Effort the efforts of
the model in plain words (Off, Low, Medium, High, Extra high), each with a check on the one in use; a choice changes the
model or the effort of every chat of the fixture, as `/model` and `/effort` did. A company has no model to choose.
There is no slash menu: a draft that starts with "/" is a message like any other. The Exact app has no microphone
(`Dictation` is not ported): the keyboard's own dictation key types into the field.

A notification with a row opens its chat at that row (`ConversationRoute` with a `messageId`): once the chat holds the row, the transcript brings it to the middle of the screen and follows its
end again only when the person scrolls there.

The actions of a page are the menu of `LibraryDocumentView`: the "…" of an open page opens the system menu. First, in
the fixture of the tests only, Share with or Stop sharing with its company; a page of a company has none. Then Pin or
Unpin (`PATCH /v1/documents/<id>` with `pinned`), for every page: the Mac keeps it in `pins` of the member's `layout.json`, a list of at most 20 page keys
(`team_phone_pages.py`). The pin shows over the field and first in All pages. Then Send a copy…,
the system share sheet with the page's words (`GET /v1/documents/<id>`, as the Swift app's `ShareLink`); and, in the
fixture of the tests only, Delete… in red, which asks "Delete this page?" with the Swift app's sentence. A page of a company has no
Delete. After a delete the open page goes back. The fixture has the company Acme of its preview, so Share with
Acme shows there.

All pages (`/library`, as All pages of the Swift app) lists every page of the Library: the pinned ones first, then
the newest, with a loader, an empty state, Try again and pull to refresh. It reads `GET /v1/documents` each time it
opens (`loadPages` in `app.ts`), so a Mac that cannot open a page still lists it. A page of the Library opens full
screen (`DocumentPage`) from a pin, from All pages, from its row in a chat or from a link: the route shows Back and one
glass "…" at the right, the page shows its own title and date, and the coconut waits while the page loads or tries
again. The page runs inside an `iframe` with `sandbox="allow-scripts"` in the HTML file. The outer frame also sets
that sandbox on Apple and the web. Android WebView cannot set a sandbox on its top-level frame.
The Mac's `GET /v1/documents/<id>/page` gives the page as one HTML file of `page_index.py` (the kit and the
photos inside, no network), for pages in files or in the database. The phone keeps it as
`app:/tmp/upload/pages/` under a filename specific to the pairing, page ID and version, one file for each page, and at most 20. After an upgrade, open a page online once to cache it for this pairing. Older cache files have no pairing ID. A Mac without that route answers
404, and the page says to update Coconuts on the Mac. The fixture has the three pages of the tabs (above) and two pages from `BotDocument.previews`, a chart and a
text, baked by `page_index.py` into `assets/fixture/pages` (2.9 MB, 934 KB as gzip, since the three tab pages are boards; the
page with Mermaid is left out: it adds 2.6 MB). A page has the look of the app (2026-12-06, `kit/page.css`): the 24 point margin, the sizes 28, 17, 15 and 13 in the weights 400 and
600, ink and gray with no blue outside a chart, hairlines in place of cards, ink buttons, and the ground of the app
(#f2f2f7, #0f0f11 in dark). The app adds no style to a page. The pages and the two charts of the fixture keep their chart colours. An
`iframe` links Exact's web views into a production binary, so a binary built before this change does not take it as an
update.

A page asks the app; it opens nothing itself. It posts one JSON string to its parent, `{"type": …}` with no version,
which the iframe's `message=` hears (`readPageAsk` in `app.ts`). The type `link` with `url`: the page file's
tap on an http(s) link sends it. The type `title` with a boolean `hidden`: the page kit sends it once at
load and then only when its large title leaves or comes back into view; the app keeps it per page (`titleTold`,
`titleUp`). An app from before 2026-12-02 reads it as an unknown type and does nothing. The app takes only http(s) with a plain host, no user name and at most 2,048
characters and a host that a browser reads as written, and opens that link at once with `openURL`, in the browser.
An unknown type or an address that fails a check does nothing. The owner's rule for every button of a page: it acts at
once and its label says what it does; there is no confirmation alert, and an action that can be taken back has Undo.

Delivered and Read (Chat.dc.html). A message sent while the agent works is a normal bubble at once, with no queue box.
Under the newest message of the person: "Sending…" while it goes, then "Delivered" (a chat with an agent of a company, and the
fixture). A send that failed says "Not Delivered" in red, and a tap sends the words again; the field keeps them. Under the last message of the person that a task held for its next turn (`queued_messages` of the task, also in its
`steering` state): "Read" once an agent row came after it, else "Delivered". A Stop cancels the task that held the
message, and no turn takes it: it stays "Delivered", also after the Mac's notice of the Stop ("Cancelled. …"), which is
an agent row. A long
press on a bubble that the task holds and no turn has taken yet opens Edit (its words in a sheet) and Delete, through the
routes of the Mac's queue (`message_queue.py`). Stop stays. The queue box, its rows and menus, Send now, Send to a new
agent, Move up and Move down, and the overlay that showed their changes at once are gone; a change shows with the Mac's
next state. The Mac still says `steering` and steers through the harness's live hook (`steers_live`): this app does not
change that.

In the main chat a message of the main agent to another agent shows as a link row (`HandoffRow`): the symbol
of a reply, the title of the chat that took the work (its `chat_title`, else the title of the task), the
agent's name and a chevron. A tap opens that chat (`chatOf` of the message's task, else the first recipient).
A page shows as a row only when the Mac posts a `document` message for it; the Mac does not link a page to the task
that made it, so no row comes for a page without that message. The fixture shows both rows.

One look. A thing that a person presses is Liquid Glass (`backgroundMaterial="glass"`, `glassInteractive`): the parts
`Control` (a capsule, 44 points high, 36 for a lesser action), and `ControlRound` and `ControlMenu` (a round control of 44, 48
or 40 points). The first action of a screen has the ink as its tint
(`-exact-glass-tint`). A control that floats over the content (the dots, the Back, the bar field and the menus) is
the regular glass with the tint `veil()`, a light or dark colour at 55% of the ground, so the words under it blur and
stay out of the way. The clear glass would show them more, so it is not used. The text field of the bar is the same glass
(`BarBox`) over the ground at 80% (`fieldFill`), so words behind it never read through its words. Everything else is flat: text, rows and pages. A group has no box: a hairline of 0.5 point and company part its
rows, and the page row and the file row of a chat are such flat entries.
At rest nothing lies behind the bar or under a top row: no ground, no fade and no scroll edge effect; the glass floats and the
rows or the page scroll under it. With the keys up, a band of the ground runs the width of the screen from 32 points over
the bar down to the keys, with a 32-point fade at its top (`keysFade`). The last row of a list scrolls clear of the bar by its own inset. A page is a web
view, which takes no inset of a native scroll: the app counts the height that the field covers (`pageFoot`) and sends
it to the outer file of the page (`{"type":"foot","y":…}`, page_index.py), which leaves that much free at the end of
the page. The outer file says in its `ready` that it takes it (`foot: true`); the file of an older Mac does not, so
the app ends that page over the field, with no fade (`pagesFooted`). The count can miss a line of the words that wraps
with no break, so the app counts long words as more lines. Until 2026-12-11 a page ended at the top of the field and
faded into the ground under it (`pageFade()`). A title of a screen
is 28 points in the content on the 24-point margin (Home, Recent, All pages), and the native bar holds only the Back. A glass
control never sits on a glass surface, except Send inside the field. Each control gives `impact-soft` at touch-down
(`-exact-press-haptic`) and scales to 0.97 on a press, except under Reduce Motion (`still`). A screen with a Back uses the
native bar, which draws the Back and the arrows as glass; only the chat has `navigationBar="none"`, so its Back and three
dots float over the messages. The native parts keep their own look, because Exact cannot restyle them: menus and
pickers, switches, the system alert, the bars of the sheets (Cancel and Save of Edit message and Rename, Cancel and
Create or Save of a group chat, Cancel and Send of the Share sheet, Done of Cost and of Color), the
list of Settings, and the keyboard.

The Ask and chat fields use equal company above and below the text. The plus and Send align with the last line,
including when a chip appears above the text.

## Photos

Photos (`MessagePhotos.swift`). A message of an agent that is one Markdown image, `![caption](address)`, with a web
address or a file of the Mac (`coconut-file://<artifact id>`), shows the photo, as does the older form (an image
address with a caption line above it) and an image that the person attached. In the chat of an agent of a company, a picture file
(`gateway_file`, by its type or its name) is a photo, and the words of its message (one line, at most 300 characters)
are its caption, not a bubble of their own; a message that is one Markdown image with an https address is a photo
too. Photos that one agent sent one after another on one day are one row. A photo keeps its own ratio and is never
cropped, so a chart shows whole: one photo is at most 280 points wide and 300 high on its side of the chat, round at
20 as the bubble of the person is; more share
one height of 180 points and scroll sideways to the edges of the screen, each with its caption under it and a hairline around it, so a white picture keeps its edge
on the white page (the Swift tile has none). A tap opens the photos full screen on black, with Close, the
caption, which one is in view and the next and the last one (`PhotoViewer`, without its zoom and swipe). The row of
Home reads "Photo: caption". A file of a chat with an agent of a company comes through the tunnel (its `files/<id>` route), one in
each answer of `loadMedia`, the newest first, while the chat misses some and the socket is open. The phone keeps a
tile of 840 pixels and a copy of 2400 for the viewer in `app:/tmp/upload/photos`, which the grants of build 19 name,
and finds them there after a launch without a download; past 400 files the first look of a launch keeps only the open
chat's. A photo shows the coconut that waits while it loads (`loader.contract`), undimmed as in Swift although the tile
takes no tap yet, and "The photo did not load." when the Mac refuses the file or it is no image the phone reads; the
next opening of the chat tries again. In the fixture the photos are the charts in `assets/fixture`.

`openFile` keeps a chat attachment in `app:/tmp/upload/files`. Sound and video use the player. An HTML file or
an agent's HTML message opens in a sandboxed frame with the policy from `safeHtml`. The copy ends in `-h.html`.
For other files Apple and the web use a frame with an empty sandbox.

Android uses `chat-file` in `modules/android/Modules.kt`. It reads the local file through Exact. A WebView with
network, file and content access turned off holds the sandboxed HTML frame. Files larger than 8 MiB show a
notice in place of the HTML preview. The PDF reader draws one page at a time. Plain text stays plain, even
when it contains markup. The preview ends with a notice if it stops at 524,288 UTF-16 code units.

A question to the person of an earlier version of the app. The app once showed such a question (a "decision" of the
Mac, with options to tap) on Home and in its chat. It no longer does: the inbox of GitHub issues replaces it. The Mac
of today sends `decisions` as an empty list in `GET /v1/state`, for an app before 2026-12-10, and an older Mac may
still send some there and in `GET /v1/updates`: the app reads none of it. The Mac of today marks no message and no
chat with `card`. The rest of this paragraph is what the app does with an older Mac. A chat that holds such a
question of an agent of a company (`card: ask` on its message) shows it as the agent's plain words, and the answer that the
person tapped then (`card: answer`, "Chose: <option>") as the person's plain words, with no buttons. In an agent's
chat, a message of the kind `decision` without words makes no row, and one with words shows them as plain text. A chat
that the app once closed by itself after such a question (`card: true` in the Mac's list of chats) and that is
archived stays out of Deleted chats.

## Group chats

A member of a company has group chats: a chat with chosen members of the company, with the company agent or with no agent
(the owner, 2026-12-10; the service: docs/team-log.md, "Group chats of phone members"). The app shows them only with a
Mac whose room view has `groups`.

- A group chat is a row of Chat, as each chat: its name, and under it the last message with the name of its writer
  ("Leo: ..."), or who is in it while it has no message. Its id is `dm-g-<room>-<group>`, which a notification opens.
- New chat, at the top of Chat, opens the sheet "New chat": the name, the agent or "No agent", and the members of the
  company, each with a check while it is chosen. Create makes the chat on the Mac (`makeGroup`) and opens it. It needs a
  member, not a name ("Name (optional)"): with no name, the app sends the members line of the chat as its name, the
  person's own name first, then the members, then the agent ("Gianfranco, Maya, Leo and Juno"), cut at a whole name to
  80 characters. The app knows the person's name from `member_name` of the room view; a Mac without it leaves
  the person out (the fixture names the person Sam). The Mac still needs a name, so it gets this one. The top of such a chat shows
  only its members line, not the made name over it. Members keeps a name. The action
  is the round button with the compose symbol at the right of the bar of Chat, across from Settings, with the title
  "Chat" in the middle, as the bar of a page tab. It is a link
  (`/do/new-group`, which `goTo` opens), because a bar button of the release binary follows only a link. On the web it is a press
  (`page.platform == "web"`), as the web gives a link to a path that is no route to the browser. The sheet
  opens at half height on glass, as Color and Rename, and a drag makes it tall.
- The chat is the transcript of a chat with an agent of a company. Each message of another member, and of the agent, has the
  name of its writer over it. The top of the chat shows the name and who is in it, in the middle of the screen
  whatever stands at its sides: beside Back is the room of the cost at the other side (`chat-cost-room`, a copy of
  its words that nobody sees), so the two sides are as wide as each other, and a long name is cut before it touches
  one. Reply and the six reactions work as
  in a chat with an agent of a company, and each member sees a reaction. A group chat takes no photo and no file yet.
- The "..." of the chat has Leave chat, and for the person who made the chat also Members: the same sheet with the name
  and the members of the chat, and Save changes them (`changeGroup`). A press on the name at the top of the chat opens
  the same Members, as the name of a group does in Messages.
- The data module keeps a group chat as a chat with an agent of a company with `group` (app.ts, `GroupOf`): only its route on
  the Mac differs (`chatBase`), so a send, a read mark and a reaction take the same path.
- The fixture has one group chat, Launch week, with Maya, Leo and Juno.

## Inbox

The inbox of a person is the GitHub issues and pull requests that are assigned to them, and the pull requests that
wait on their review, shown as they are on GitHub
([issues.md](issues.md)). The phone signs in to GitHub and asks GitHub itself, as that person. The Mac is not involved.

The sign-in (`github`). Settings has one row, GitHub, with the login name of the person or "Sign in". It opens a screen.
A phone that is not signed in gets a code from GitHub there and shows it large, with Open GitHub (the page of
github.com that takes the code, in the browser) and Copy. The screen closes by itself once GitHub has the code. A code
that ended, or a sign-in that the person cancelled on GitHub, says so, with "Get a new code". A phone that is signed in
sees "Signed in as <login>" and Sign out, which forgets the token. The screen has no tab bar and no Ask field.

The list. The Chat tab starts with the section Inbox, above its chats. Each row has the title (up to three lines), its
age at the right, and one gray line: "Review requested" for a pull request that waits on the review of the person and
is not assigned to them, else "Pull request" for a pull request, the repository and the number, and the ticked
checkboxes of its task list ("shop#412 · 1 of 3"). A phone that is not signed in has one quiet row in place of the
list, "Sign in to GitHub to see what waits on you", which opens the sign-in; after a 401 of GitHub the row says
"Sign in to GitHub again." When a read of GitHub fails, one quiet line under the heading says why, and the last list
stays. Signed in with nothing waiting and no such line, there is no section. The list has no pull to refresh: it is
read again when the Chat tab or Home of the one bar shows, once a minute while it shows, and after each act. Home of the one bar starts with the
same section (One bar). In a layout with no Chat tab, Recent has these rows over its chats, from the same parts
(The layouts of a company), and reads the inbox again while it shows.

The page of an issue (`issue`, `IssuePage` in `parts.contract`). A tap on a row opens it: the title, one gray line
(the repository and the number, who opened it, its labels), the body as Markdown, and the task list as checkboxes. A
tap ticks or clears a checkbox at once, and the phone then ticks it on GitHub. When GitHub refuses, the issue changed
on GitHub since the phone read it, or GitHub is out of reach, the checkbox goes back and one line over the field says
why. A row of the task list is the control (the design audit of 2026-12-13): 44 points high at least, and a tap on
the box or on its words ticks it, as a row of Reminders; VoiceOver reads one checkbox with the words. The comments follow, oldest first: who wrote each, its age and its words. They load when the page opens and again
when their count changes. The field at the foot writes a comment. Open on GitHub opens the issue in the browser. Close
issue closes an issue at once, with no question, and the page goes back to the list; a pull request has no Close issue.
A pull request shows above its acts how its checks went and, when it cannot merge now, why (`issue-checks`,
`issue-merge-state`). Approve (`issue-approve`) approves its head at once and then says Approved. Merge (`issue-merge`)
is off until GitHub says it can merge, asks first (the alert `merge-pull`, "Merge this pull request?"), and after the
merge the page goes back to the list. An item that left the inbox while its page is open says so, with Back.

Going through the inbox (`WalkStart`, `WalkBar` in `parts.contract`; issues.md, "Going through the inbox"). With more
than one item, the first row of the section is "Go through all 4" (`issues-walk` on Chat, `home-walk` on Home of the one
bar), in the orange of the rows under it. It opens the page of the first item; `walkNext` puts the next item that is
still in the inbox in the place of that page (`replace`, so Back is the inbox). The bar over the comment field has a
line that fills, "2 of 4" (`walk-count`) and one control (`walk-next`): Skip, then Next with the ink tint once an act of
the person went to GitHub on the item, and Done on the last. Close issue and a merge go on by themselves. After the last
item the page says "You answered 3 of 4." (`walk-done`), with Back to the inbox. A row of the inbox opens its page
without the bar.

Data (`app.ts`, Issues). The token is in the secret store (`secret.keep coconut-github`), and the grants name
`https://github.com` (the sign-in) and `https://api.github.com` (everything else). `loadGithub` says whether the phone
is signed in and as whom. `startGithub` asks for a code, `pollGithub` asks whether the person typed it and keeps the
token, `dropGithubAsk` drops a code that the person left, and `signOutGithub` forgets the token. `readIssues` is one
read of the search of GitHub, and `loadIssues` gives the screens the last list with why the last read failed. `loadPull`
reads one pull request (checks, merge state, the review of the person, the merge methods); `actIssue` with
`approve` or `merge` sends the review or the merge with the head sha that the page showed.
`loadIssueComments` reads the comments of one item. `actIssue` writes a comment, a tick or a close to GitHub and puts
the item of the answer into the list at once. No act is sent twice by itself. The app reads no key of the Mac for the
inbox: an older Mac still sends `has.issues`, `issues` and `issues_fault`, and the app does not look at them. The fixture
is signed in as `fixture` with four items and one top priority; its acts, its sign-out and its sign-in change them in memory, with no network.

## The alert at the top

Each tab screen (a page tab, Chat) and Home of the one bar has one place for an alert, under the bar of the screen and
over its content (`TopAlert` in `parts.contract`). It shows one thing at most, the first of these that holds:

1. **No connection to the Mac.** A paired phone that has had no connection to its Mac for more than 5 seconds
   (`connectGrace` of `app.contract`) says "Not connected to your Mac", with one gray line under it: why, when the app
   knows (the banner of a round that failed, as "Your Mac does not answer. Check that it is awake."), else "Trying
   again…". A device with no network at all (`onLine` of `exactPage`) says "No internet connection" and "Coconuts
   connects again when you are back online". The Android host of this Exact does not report it, so an Android phone
   says "Not connected to your Mac" there too. A tap starts a new round now (`reconnectNow`, at most once in 10 seconds)
   and reads the state again. The alert goes by itself when the Mac answers.
2. **The top priority.** A phone that is signed in to GitHub shows the open issue with the label `top priority`
   ([issues.md](issues.md), "The top priority"): "Top priority" small in the orange of an issue that waits, and the
   title of the issue on two lines at most. A tap opens the page of the issue.

With neither, the place is not there, and the screen is as before. The alert is in the flow of the screen: it takes its
own height and covers nothing, so the tab bar, the field of Ask and the one bar stay where they are. On a page tab and
on Chat it stays under the bar while the content scrolls; on Home it is the first row of the list, under the two glass
buttons. A search of the bar covers the screen, so it hides the alert.

The 5 seconds are counted on the clock while the app is in front (`lostAt`, `lostLong`), and each return to the app
starts them again. So the connection of a launch and of a return shows no alert, as it shows no banner (Live data,
"Reads"; #599). Until the alert shows, the line "Connecting to <Mac>…" of the screens is as before; the alert takes its
place, with the same words under its title when they say why.

The card is white on the ground, round at 14 and 44 points high at least, and the whole card is the control. The
warning has the alert sign and its title in the red of a failure (`attention`). VoiceOver reads the card as one button:
its words, then what a tap does. Its title stops growing at 24 points and its small lines at 20, as a row of the inbox.

Data. `home.connected` is the connection (`loadHome`). The top priority is `top` of `loadIssues`, at most one issue,
which `readIssues` reads with the inbox (issues.md). The page of an issue finds it there when it is no item of the
inbox, and `actIssue` takes a comment and Close issue on it. In the fixture it is the issue #390 of `fixtureIssues`.
The fixture has no Mac, so it never shows the alert of the connection; the tests of that alert answer `loadHome`, so
only `contract verify` runs them.

Nothing here needs a new binary: no native module, no grant and no key of `app.json`. `onLine` is a fact that the host
of Exact answers to any Contract that reads it.

## The fixture of the tests

The app has no demo (the owner, 2026-12-10: "remove demo"). A phone without a pairing shows the pairing screen and
nothing else. Notes in this file from before that day say "the demo": a person then reached the fixture with "Try the
demo" on the pairing screen.

The tests have no Mac, so they read a fixture: `preview.json`, `team-preview.json` and `assets/fixture`, with the answers
of `app.ts` where `useLive` is false. Two things must both hold before a screen reads it:

- The build has the setting `COCONUT_FIXTURE=1` (`env` of `app.json`). Exact writes the value into the module at the
  build. It is not a setting of a launch, so a built app cannot change it. `exact.mjs` sets it for `test` and `verify`
  only. The workflows that build for a person (`release`, `push`, TestFlight) do not set it. Never put it in a `.env`
  file.
- The kept state `fixture` of `app.contract` is true. No action writes it. A test starts with `stored fixture true`.
  A test without that line starts on the pairing screen.

A test asks the fixture for a case with a second kept state, `stored fixtureCase "<name>"` (`FIXTURE_CASES` of
`app.ts`). No action writes it, and only the answers of the fixture read it, so it does nothing on a paired phone
(`keychain-unread` is read before the app knows its mode, in a build with `COCONUT_FIXTURE=1` only). The
web runner skips a test with `answer source` (only `contract verify` answers a source), so the tests of these cases use
the state and run on each host:

| Case | What the fixture answers |
|---|---|
| `layout-unread` | The read of the layout fails: the phone keeps its copy |
| `layout-refused` | The write of a chosen layout fails |
| `one-layout` | A Mac of before the layouts: the page tabs alone, so one layout and no choice |
| `no-people` | A Mac of before the list of the members: no People in Settings |
| `placed` | The operator placed Leo on his layout (`by: "company"`), and Ines has a `by` that the app does not know |
| `empty` | A company with no chat, no page and no turn of an agent |
| `page-unloaded` | No page loads |
| `keychain-unread` | The Keychain does not say whether the phone is paired: the ground alone, and the app asks again |

The inbox of GitHub has no such case: the test of the empty Chat signs out of GitHub first.

So in a build for a person no tap and no link reaches the fixture. Its code and its files still ship in that build,
unused. A hand drive has no step that sets a kept state. To see a screen of the fixture, write a test that ends on it
and add a `screenshot` step. The fixture's agents do not answer a message.

Some parts show only in the fixture today, by the comments of `app.ts`: the main agent, Model and Effort, Share with
and Delete of a page, a new chat with an agent of the Mac, Stop, and Edit of a held message. A company has none of
them. They are older code. Their removal is a change of its own.

## Live data

Pairing. Without a pairing the app shows `pair <code>`, a one-time code of 16 random bytes, and makes the rendezvous box
of the code on the relay (`docs/relay-transport.md`, "Pairing code from the iPhone"). What the cell copies, and what
Share gives the system share sheet, is the whole sentence an agent can act on in any chat, `pairPrompt`: "Pair my iPhone
with Coconuts on this Mac: run `coconuts member pair <code> <my name>`, with my name in place of <my name>." The person sends it
to Coconuts on the Mac, whose agent runs `coconuts member pair <code> <member>`, which seals a setup into the box. The app opens it, pairs
with Noise IKpsk2 and `POST /v1/pair` (device name "Coconuts on Exact"), and keeps the Mac's route and key, its own key,
the device token and the relay's client token in the Keychain (`secret.keep coconut-pairing`). The other way round, the
Mac makes the link (`coconuts member invite`, `docs/install-and-update.md` "Pair the iPhone"): the app owns the `coconut`
scheme (`app.json` `host.ios.urlSchemes`), so the link opens it at the `pair` route, which takes the token as the setup
in place of the answer in the box (`takeLink`), and the same link pasted into the field of the pairing screen does the
same. The screen has no other way into the app (the owner, 2026-12-10: "remove demo").

Scan a code. The Mac prints the pairing link as a QR code too (`coconuts member invite`), so the pairing screen offers "Or
scan the code from your Mac": the back camera opens over the screen (`pair-viewfinder`), `detectedBarcodes` reads QR
codes from its track, and the first `coconut://pair/` value goes the way of a pasted link (`typeLink`). Anything else in
the code says so under the viewfinder, and Cancel stops the camera. The button shows only where the platform reads QR
codes and has a camera (`canScan`: `getSupportedFormats()` lists `qr_code`, `cameraStatus().available`), which is a
phone and not the web build: Chrome's headless shell here has no `BarcodeDetector`. The grant `device.camera
scanPurpose` is new, so this ships in a new binary.

Pairing at a launch. The app shows the pairing screen and makes a code only when the Keychain answered that it holds
no pairing (`answered` of `loadSaved`, `noPairing` in `app.contract`). While the read runs, and after a read that
failed, the screen shows the ground alone, with a spinner once a read failed. The app then reads again after 1 second,
twice after 3 seconds, then every 15 seconds, and each time it comes to the front. `loadPairing` keeps only a pairing
that it found, so a later read asks the Keychain again. Exact gives a Keychain item that it could not read at the
launch as none, and reads again later. So a Keychain that shows no pairing is in doubt while the phone still keeps a
state of a Mac in its cache: `loadSaved` then answers 6 times that it cannot tell, and after that it shows the pairing
screen. A phone that this run unpaired, or that the Mac refused, shows the pairing screen at once. The reason:
after an update from TestFlight a paired phone showed the pairing screen and a new code, and minutes later it
connected with its old pairing.

The screen copies the welcome screen of Fitness (measured, exact-look/metrics.md): the heading "Pair with your Mac" on
the left in Title 1 medium, then three rows of a symbol in the label colour and a medium title: "Open Coconuts on your Mac"
with "Start a chat with Coconut. To join your company, send the command to the person who runs its Mac."; "Send this command" with the command in a cell (monospaced, one line at the
usual sizes; a tap on the cell copies it and shows "Copied" in its place for two seconds) and, under it, "Share" and the
note "Copy and Share give the whole sentence, with the code in it."; "This iPhone connects" with
the live state ("Waiting for your Mac…" with the spinner, "This code ended.", or what went wrong with its cause). At
the bottom one primary button, "Copy the sentence" ("New code" once a code ended and no new one came, "Try again" when
the iPhone could not make a code). A code that ends gets a new one by itself. The pairing
code is a resource keyed by the launch, so a code of an earlier launch, which the Mac no longer waits for, never
shows. The rows scroll on a small iPhone and at the largest text sizes; the buttons stay.

Connection. Exact's sockets send no headers, so the relay gives a socket ticket for the client token
(`POST /v1/tunnels/<route>/client-ticket`, one use, 60 seconds) and the app opens `/client?ticket=`. A round is one
socket: `prepare` gets the ticket, `socket` is the stream resource, and `sync` does the handshake and the reads. The
socket's mapper only queues bytes and wakes the answer that waits; the handshake and the frames run in answers that
`await scheduler.yield()` between steps. A waiting answer goes on only when another answer is asked, so `deliver` is
asked for each event of the socket. An answer may send on the socket only in its own turns, which Exact restores after
an `await`: chain requests with `await`, never with a plain `.then`.

Reads. The first read is the whole state, `GET /v1/state` (recent, gzip: about 150 KB on the wire for 620 KB of
state). Each read after it is `GET /v1/updates?after=<cursor>&wait=20` (`X-Coconut-Updates: 4`, as the Swift app
sends it), with `&drafts=1` while Streaming is on, and with `&viewing=<chat ID>` while the app is in front with a chat on top (the ID of `navigate`, `dm-t-<room>-<entry>[-<thread>]`), so the Mac holds the notification of a message that the chat shows: the Mac holds it until something changes or 20 seconds pass, and the app merges what changed into the state
it keeps, as `StateUpdates.applying` does (bots whole, tasks, messages and files by id, the removed ones out, or a
whole state in `reset` when the Mac cannot list the changes, for example after a new chat). The next read starts as the
last one ends. The state outlives a round: the first read of a
new socket asks only for the changes since its cursor, without waiting, so a round after a failure clears the banner
at once. A round whose socket closed or whose read failed gives way to a new one after 15 seconds. No read is asked
again while it runs, which would let it go with its timeout, and none starts while an update waits. A socket that ends
after its round read the Mac is no fault: iOS ends it while the app is in the background, and the network or the relay
can end it at any time. The next round then starts at once (`retryingNow`, at most once in 10 seconds, else after 3),
and Home shows no banner meanwhile, as the Swift app shows a lost connection as connecting (`TunnelConnection.State`);
a revoked pairing, a socket that the relay refuses and a round that fails after it still say why. On build 35 each
return to the app showed "The connection to your Mac ended." for several seconds (#599).

Requests side by side. `tunnel.ts` sends each request as its own stream, as the Swift app does, so a Send or an answer
goes while a read of updates waits on the Mac. Both keys number their messages, so one answer at a time seals and one
reads: the reader opens the next message and hands its frame to the request of its stream. Each request waits for
each frame for its own time, 20 seconds, or 45 for a read of updates; one that runs out sends CANCEL and fails alone,
and an ended socket fails them all. A write no longer asks for a read after it: the change it makes ends the read that
waits. A read of the companies (`readSpaces`) asks for its companies, agents and chats side by side, at most six requests at
once, and keeps the order of the Mac's lists. A send in a chat with an agent of a company and a new chat wait for no read of
the companies: the Mac answers the message as the chat of its thread shows it (`tookMessage`). An answer that names no
thread, as for the words of a page link, waits for a read of the companies. A read of the companies that started before a
write of a chat that the Mac took (a send, a new chat, Delete or Restore: `wrote`) applies nothing, so it cannot undo
that write on the screen; it reads the companies again once, because the phone can have seen the event of that write
already. One read of the companies runs at a time, and at most one waits behind it: every event, send or page link that
asks for a read meanwhile joins the one that waits. A caller waits for the running read with `await` and starts the
next read itself, so the next read runs in that caller's answer: a socket sends only in an answer. A read ends only when
all its requests have ended, also when one of them fails, so two reads never share the six places. A
reaction that the phone applies to its copy of a chat clears the `changed` of that chat, so the next read asks for its
page. A read asks for the messages of a chat only when the Mac's list of its chats (`changed`, the unread count) differs from
the copy that the phone holds, or when the phone holds none; every other chat keeps its messages. A Mac before
`changed` gets every page, as before. So after a Delete in a company of 28 chats, the read asks for the rooms and the
list of chats, and for no page; before, it asked for 28 pages. A read of the companies and a list of pages apply only
when their read started after the one on the screen. A message to an agent of a company keeps its rows in `outgoing` while it
waits, so a rebuild keeps them. A Restore keeps a chat that a read of the companies listed meanwhile, and keeps the old
messages when its page fails. A Restore reads only the newest page of its own chat.

At once. A change of the person shows on the screen before the Mac has it, and its request goes after; a refusal puts
the screen back and says why where the person looks. Each such source answers a `Change` (`shapes.contract`) with the
id of its request; `commitChange` sends it, in the order of the taps (`shown`, then `committed`, both queues). A
change that the Mac's state does not show yet stays over each new read of the state (`showing` in `app.ts`) until the
state shows it, or three reads after the Mac took it. Each request has its own entry, so its answer changes only that
entry. Work hours, notifications and the model keep the state that the Mac last confirmed apart from the edits that
wait (`withPending`): the screen shows the confirmed state with each waiting edit over it, a request sends the
confirmed state with its own edit only, and a refusal drops only its own edit. A reaction is an entry of its own over
the message, and each page edit (Pin, a share, Delete) is an entry of its own. Mark read sends the newest message that
the chat held when the person opened it (`first` for an agent of a company, `message_id` for an agent of the Mac), and hides
the unread mark only while no newer message comes; the chat of an agent of a company then shows the unread count of the Mac's
answer. Before the Mac answers, a refusal puts back the state that the phone kept (`keptSnap`). The next text size
step starts from the size on the screen, and Undo is off while an Undo waits. What shows at once, and
where a refusal says why:

| Change | Where the reason shows |
|---|---|
| Delete of a chat (swipe or menu), Restore in Settings | The line of the bar; the Deleted chats section of Settings |
| Stop, a reaction, Edit and Delete of a held message | Over the composer of the chat |
| Mark read | Nowhere: the unread mark comes back |
| Model and Effort | A row of the chat, as before |
| Pin and Unpin, a share with a company, Delete of a page (after its question) | The page or All pages; else the line of the bar |
| Text size by a sentence, and its Undo | The line of the bar |

The work hours have no schedule in the answer of `PUT /v1/device/push`, so one read follows it, behind the screen. Only
the answer of the newest text size send changes the held size and the Undo: an older answer cannot clear the Undo of a
newer change. A page always reads its file before it opens, so a page that the Mac made private never opens from the
phone's copy. Not at once: a new chat with an id of the phone and several unsent messages in a row.

Answers that Exact stops. Every answer shares the one session, and Exact can stop an answer on its way: a newer send
of a mutation that keeps the newest reply, or a resource asked again, lets the answer in flight go, whose pauses then
fail and whose sends throw, and the runner takes back what a turn sent when that turn went over its 100 ms. Nonces count
up strictly, and the Mac closes a session at a skipped one. Until build 19's second update, a write let go beside the
read of updates sealed its CANCEL, which took a nonce and never left, and a reader let go dropped a message it had
taken: either way the Mac closed the session, and every write until the next round, 15 seconds later, said "Your Mac
is not connected." That fits #575, where each `/model` and `/effort` on a phone said so and the connection went on and
off. Now a message is sealed on a copy of the send cipher and the session moves on only once it went, in a turn of its
own after the work that made it; a reader let go puts its message back for the next one, and only a message that does
not open ends the session; the writes are `queue` mutations, so a second tap waits for the first; a write waits up to
25 seconds for the next round instead of failing at once; and a round whose session read the Mac gives way to the next
after 3 seconds (`live.quick`), not 15. A page of updates no longer sorts every message of the Mac, and `fromSnapshot`
groups the messages by chat in one pass: a page of 900 messages took 0.8 ms under bun, against 1.6 ms on main, which a
phone without a JIT pays several times over on its main thread.

Attachments. The plus of the composer offers Attach file and Photo library, Exact's pickers, which copy each file into
`app:/tmp/picked`. Paste in the field of the bar or of a chat with a picture on the clipboard adds the picture as one
more photo (`pastePhoto`, `pastePhotos`): Exact gives the paste's picture as a `doc:` file, and the app copies it into
`app:/tmp/upload` under the grant `fs.read doc:/`, which needs a new binary. Text pastes as before. Send shows the message at once (`queueMessage`), with a row for each file, and then sends it
(`sendMessage`): each file goes up with `POST /v1/team/rooms/<room>/files` (the name, the type and the bytes in
base64), and the message names them in `files`. A file of the file picker goes as it is, from
1 byte to 4 MB. A photo goes as `FileFit` sends it in an agent chat: as it is when it fits 2400 pixels and 4 MB and is
no HEIC or HEIF image, a GIF always, and any other photo as a JPEG of at most 2400 pixels and 4 MB at quality 0.8
(`storage.fs.compressImage` into `app:/tmp/upload`, removed after its upload). Exact lets one answer send 1 MiB on a
socket in all its turns (`socket answer exceeds 1 MiB`), and a message and its files go in one answer, so the files of
a message take about 750 KB in all, as base64 in frames: a photo becomes a JPEG that fits what the message leaves, and
files that do not fit stop the message before anything goes, with "The files of one message can take about 750 KB in
this app." Before that limit was known, a larger upload failed in the middle and broke the session. Sending a file in
parts over more answers would lift it. The base64 goes straight into the bytes
of the body, part by part with a pause between, so a file of 4 MB makes no string of 5.6 MB. The rows of a message
stay (`outgoing`) while new states of the Mac come, until a state shows it. The Mac answers a message with its task,
not the message, so a state shows it when it holds a message of the person with that text and an id that the chat did
not have at Send; a state that comes before the answer of the send does too, so no row shows twice. A send that went
and that two states do not show goes with the third. A send that fails says why under its rows until the next send of
the chat. Reading the files needs the grants `fs.read app:/tmp/picked`, `fs.read
app:/tmp/upload` and `fs.write app:/tmp/upload`, so attachments need a new binary: build 5 keeps its last update.

Cache. The phone keeps the last state of the Mac in SQLite (`app:/data/coconut.db`, one row of the table `snapshot`:
the route of the Mac and its state as JSON, with the chats with the agents of a company and their newest 50 messages each, kept with
no typing sign), as the Swift app keeps `snapshot.json`. `loadSaved` of a launch with
a pairing reads it before the first screen, and `sync` again before the socket opens (three times in all while the storage does not answer). Each waits at most 1.5 seconds for the read, so a slow storage holds neither the first screen nor the connection; a state that comes later shows with the next answer of `sync`. So Home and the
chats show at once, also without the Mac, with "Connecting to <Mac>…" or the reason that the relay or the Mac does not
answer until it does (a ticket of the relay that fails says why with the next answer of `sync`). Sends then fail with
that reason. The first read of the launch still takes the whole state, which replaces the kept one, so a kept state
never grows with the updates of earlier launches; the Swift app goes on from the kept cursor instead. While changes
stream, the state is written at most every 10 seconds of the Mac's clock, because a data module reads no clock, and a
read that brings no change writes what is left. The first write for another Mac removes the state of the last one, and
a phone that is no longer paired removes it with the pairing, with the opened files of the company and the photos. Limit: a
download of a file or a photo that ends after the unpairing writes its file again. An open database locks its file, so the uses of the cache
wait for each other. The grant `sqlite.open app:/data/coconut.db` needs a new binary, as the grants of attachments do.

Checked. Every primitive of `crypto.ts` against `node:crypto` with random inputs (SHA-256 and HMAC at every length to
200 bytes and beyond, HKDF, ChaCha20-Poly1305 both ways and a changed byte, X25519 keys and secrets), the test vector of
the rendezvous box, a version 3 link, and a rekey. `tunnel.ts` under bun against the live relay and this Mac: box,
`coconuts member pair`, IKpsk2, pairing, IK, the state. The web build of the app (`bun exact.mjs web`) in Chromium against the
live relay: the code, the pairing, Home with the Mac's 17 chats, a chat, and a launch again with the kept pairing.
Chromium ran without web security for that check, because the relay sends no CORS headers. Not checked: a phone,
whose harness may be slower than this Mac (without a JIT, here: an X25519 in 17 ms, a 60 KB frame in 17 ms), and Send,
answers and Stop against the Mac, which would have written in the person's chats.

The requests side by side, under bun against a Mac in memory with real ciphers, so a message opened out of order fails:
a write answered while a read of updates waits, two answers of 1.5 MB at once with their window grants, a write and a
reader that each run out of time alone (the write sends CANCEL), an ended socket that fails every request, a ping, an
upload of 2.5 MB beside a read, and eight requests at once. The merge of updates against the service of main in
fixture mode (an empty data folder, no relay): a state, then a new chat and its turn read as updates (one page was a
`reset`), gave the same messages, bots, blockers, files, task statuses and chats as a fresh state. Not checked: the reads
in Exact itself, on the web host or a phone (the disk had 7.4 GB free), and the socket of the relay.

The answers that Exact stops, under bun against a Mac in memory with real ciphers that closes a session at a message
that does not open, each request an answer of its own (AsyncLocalStorage keeps whose turn runs after an await, as
Exact's async helper does), whose pauses reject and whose sends throw once it is let go: a reader let go before the Mac
answers, a write let go while it waits beside the read of updates, and a message let go while it opens. On main the
request after each failed ("A message from the Mac did not decrypt.", "The connection to your Mac ended.") and the Mac
closed the session at a skipped nonce, or the session broke; with the fix each request after them went and the Mac kept
the session. Also under bun: a page of 900 messages shows the same chats as on main, a write that finds no connection
goes once the next one opens, and the files of a message stay within 1 MiB (two files of 700 KB in all go, 900 KB stop
before anything goes, a HEIC photo becomes a JPEG that fits beside a file). Not checked: Exact's runner itself (its
let-go answers and overruns on a phone), the quick round of `retryingSoon`, and the limit of 1 MiB on a device.

`/model` and `/effort` under bun against the fixture: a slash alone offers both, `/m` completes to `/model `, the models
and the efforts of the model list with a mark on the one in use, a name filters them, a model brings its own default
effort, an effort the model lacks is refused, and the working line names the new model.

Attachments under bun against the service of main in fixture mode, with a stand-in of the tunnel that sends each
request to it and a storage in memory: the body is JSON whose base64 is the file at every length around a part, words
and a PDF of 1.5 MB show at once and keep their rows while a new state comes, the Mac keeps the same bytes, files alone
go with the hidden marker, a HEIC photo of 4032 pixels goes as a JPEG through `compressImage` with 2400 pixels, 4 MB and
0.8 and its copy goes away, a JPEG of 1200 pixels and a GIF of 3000 go as they are, a file over 4 MB and 21 files do not
go and the chat says why, the rows stay until a state shows the message, a state that comes before the answer of the
send shows it once, a send that states do not show goes with the third, and the demo names the files. Not checked:
Exact's pickers and `compressImage` on a phone,
and the time an upload of 4 MB takes there (base64, ChaCha20-Poly1305 in TypeScript, the relay).

The cache under bun against the service of main in fixture mode, with bun:sqlite in place of Exact's SQLite and its
lock (a second open fails while one is open): the first state is kept for the route of the pairing, a change within 10
seconds of the last write waits and a read with no change writes it, a launch without the Mac shows the kept chats at
once with Connecting and a chat with its messages and times, a Mac that does not answer keeps them with its reason,
the first read when the Mac answers is the whole state and Connecting goes, another Mac shows nothing of the first and
its first state replaces the row, a phone that is no longer paired keeps no state, a damaged row shows nothing, a read
of the cache that fails is tried again, and no use of the database met another. Not checked: Exact's SQLite on a phone, and the time the JSON of a real state takes
there (620 KB for this Mac's, against 2 KB in the fixture).

On a phone. Gianfranco installed build 0.1.0 (5) from AppDrop on his iPhone on 2026-11-19 and reported the steps of
issue #573 (the pairing, his chats, a chat, Send, a blocker, Stop and a relaunch) as done. AppDrop's sign-in to Apple
failed twice before that with "Couldn't sign in to Apple", and an app-specific password got the install through. The
first update of that build's stream titles the list of Home Chats, as the Swift app does; it checks that updates reach
a phone. It reached his iPhone, but the title read Chats only after he quit the app and opened it again. An update
that carries `app.ts` applies only when no request runs, and the 15-second read was asked again whether or not the
last one had ended: asking again lets the last read go with its timeout, so a socket that died while the phone was in
the background kept a read running for good, and the update waited for the next launch. Now `syncing` starts no read
while one runs or while an update waits (`exactDelivery().staged`), and the number of the running update is part of
the round, so the new data module of an applied update opens its own socket instead of waiting on the old one's.
Gianfranco loaded that fix with two launches. The next visible update, the tabs Working and Idle under the title
(7fa2af5), applied while the app stayed open: the tabs showed up in the first minute, without a relaunch or a switch
to another app, and his chats and the pairing stayed. That ended the check of build 5 on a phone (#573, closed).

Build 0.1.0 (19), built by the workflow on 2026-11-19, adds the grants of attachments and the cache, so it is a new
binary with a stream of its own (`e06cea81`), whose first update carries main at f7d0ad1. Build 5 cannot take a module
with those grants and keeps its last update (f434da9: the reads of updates, `/model` and `/effort`). Build 19 is on the
AppDrop link, and its check on a phone is #575: the install over build 5, a photo and a file, `/model` and `/effort`,
and a launch in Airplane Mode.

Gianfranco installed build 19 over build 5 on 2026-11-20. A photo and a file with words reached his agent, and a
launch in Airplane Mode showed his last chats with the reason at the top. `/model` and `/effort` listed his Mac's models
and efforts with the mark on the one in use, but each choice said "The model did not change: Your Mac is not
connected.", the connection went on and off, and the app dropped frames while he moved around in it. The cause was the
one of "Answers that Exact stops" under Live data, as far as a check without a phone shows (a check under bun makes
the same failures on main), and its fix is the next update of the stream; the frames dropped are the data module's work
on the main thread (placement `main`, which a worker cannot replace, because a worker has no socket to send on), of
which the reads of a page now do less.

That fix reached his iPhone as the second update of the stream (seq 2), and on 2026-11-20 a model he chose with
`/model` took effect on his Mac. The menu then stayed open, with the mark on the old model, until he started the app
again. A resource whose `when` turns false keeps the answer it showed (Exact's `when`, and its test
`closing_lets_go_of_the_request_and_keeps_the_value`), and the menu showed whenever `slash` had rows: a chosen model
empties the box, which closed the gate of `slash` and left its rows on the screen, and Send would then have run their
first row in place of sending the words. Now the menu and Send read the rows only while the draft starts with a slash,
an empty draft asks `suggest` once more, which empties them, and a model or an effort that the Mac took asks the menu
again, so a `/model` typed before the Mac answered moves its mark. It went out the same day as seq 3. Checked by
reading, against Exact's rules and tests of `when` and `current`; not checked: the menu itself in Exact, on a phone or
the web host.

Gianfranco did not report on seq 3 before #575 closed on 2026-11-24, which ended the check of build 19 on a phone. Not
checked there: the menu after a pick, and whether the app still drops frames.

### POST /v1/decide

`POST /v1/decide` says what one sentence of the bar wants: open a place, change the layout, edit
the open page, or ask the agent (`backend/coconut/decide.py`, a port of `exact/proto/route.mjs` of the branch
`proto-live-layout`). The service serves it to the phone of a member
(`team_phones.py`). One model call with no tools answers it; it is no agent turn, because the app needs it in under a
second. The route reads only the request and the settings file, so a phone member sends only their own context.

The request has strings only, and the app sends its own data. The context has at most 32 KiB.

- `sentence`: the words, 1 to 1,000 characters.
- `screen`: what the person looks at, for example `the Inbox` or `a page`.
- An app before 2026-12-10 also sent `card` and `options`, a question to the person and its options. The route reads
  neither, as each other key that it does not know.
- `go`: one line for each place: `kind<TAB>id<TAB>name`, where `kind` is `pin`, `page` or `chat`.
- `peek`: true at a pause in typing. The route ignores it.

The answer (200):

- `action`: `open`, `layout`, `edit`, `ask` or `choose`.
- `reason` of `choose`: `unsure`, `error`, or empty.
- `intent`, `target`, `targetKind` and `targetName` (the place to open).
- `element`, `operation` and `color`: the change of the layout (the ids of `exact/layout-map.ts`).
- `scores`: `intent`, `target` and `layout`, each from 0 to 1.
- `ms`: the time of the model call. `error`: empty, or why the model gave no answer. With an error the answer has only
  `action` (`choose`), `reason` (`error`), `ms` and `error`, and the app uses its own match. The service gives this
  answer when the model takes more than 2 seconds for the whole call, answers with a redirect or an HTTP error, or
  gives an answer that does not fit the request. A layout change that the app cannot
  apply (an operation of another element, `recolor` without a known color) gives `choose` with `reason` `unsure`.

The instructions to the model are fixed. The screen and the places go to the model as JSON data in a
message of their own, because a shared page title is text of another person.

On a Mac with no person, the route answers 409 while the company of the phone is not active.

Other answers: 503 when the Mac has no settings file, 400 for a bad request, 401 for a caller that is not paired.

```json
{"sentence": "open the revenue", "screen": "the Inbox",
 "go": "pin\tpreview-week\tRevenue this week\nchat\trefunds\tFriday refunds sent twice", "peek": false}
{"intent": "open", "target": "preview-week", "targetKind": "pin", "targetName": "Revenue this week",
 "element": "none", "operation": "none", "color": "none", "reason": "",
 "scores": {"intent": 0.97, "target": 0.93, "layout": 0.02}, "action": "open", "ms": 312, "error": ""}
```

The provider is a setting of the Mac: `<data>/connections/decide.json`, mode 0600, with `url` (an `https` endpoint that
takes the request of `decide.body_of` and answers `answers` and `usage`), `model`, and `key` or `key_file` (a path to a
file with the key, also mode 0600). The code has no default provider. To put a key there without showing it:

```sh
read -rs KEY && umask 077 && mkdir -p "<data>/connections" && printf '{"url": "%s", "model": "%s", "key": "%s"}\n' "<url>" "<model>" "$KEY" \
  > "<data>/connections/decide.json"; unset KEY
```

Each call with tokens writes one row of `turn_usage` under the agent `decide`, so Spend counts it. The one service
has no usage record, so it keeps nothing of a call. The key is in no log, answer or error.

## One bar

The one bar is the layout of the app with no tab bar (a layout of the company, chosen in the section Layout of Settings; until 2026-12-13 the member's switch One bar), for one agent and one person: no tab bar, a Home, the pages, and one field at
the foot of every screen. It is the prototype of the branch `proto-live-layout` (the canvas "Coconut: one bar" v5,
accepted 2026-12-03), with live data in place of the prototype's own model calls. The owner deleted the tab layout on
2026-12-04, a tab layout came back that night, it was deleted again on 2026-12-05, and the owner asked for the tabs
back as the default on 2026-12-09. Since 2026-12-13 a layout of the company with `oneBar: true` is the one bar, and a member has it by choosing that layout; `oneBar: true` in a member's `layout.json` of version 2, from before, puts the member on the layout `one-bar` of the company until the member chooses.

The agent of the bar is the agent of the person's company: the first agent of a company on the Mac (`home.spaceAgents`, the company
agents of `GET /v1/team/rooms`). A Mac with no company gives the person's main agent. No name is in the code.

What each part does:

- Home, as Health's Summary: no title (the owner wants the company, 2026-12-04), so Inbox starts 8 points under the
  status bar, and nothing lies behind it. Inbox is the section of the Chat tab (Inbox, above): the issues and pull
  requests assigned to the person and the pull requests that wait on their review, the newest change first, each a flat row (`IssueLine`) that opens the issue as a
  page; the row that offers the sign-in to GitHub when the phone is not signed in; and one quiet line when a read of
  GitHub failed. Signed in with nothing waiting, there is no such section. In progress is the chats whose agent runs a turn now (`step > 0`),
  each a row of one line with how long it runs ("4 min"), as Health's highlights; the eye at the top left opens
  Recent. 24 points separate the two sections. With neither, a gray "Nothing here yet"
  stands in the middle with "Ask <agent> in the field below." Before the first state of the Mac, the coconut waits.
- The bar contains a plain plus (Photo library, Attach file), the text field, and Send. The field grows one line at a time to five lines, then scrolls; its inner company stays still outside the
  words that scroll, and it shows five whole lines, so no half line shows at its edge. The plus and Send stay on its last
  line. The field floats above the list. Rows can scroll under it to the foot of the screen. A page scrolls under it in the same way. While the field is in use, a soft ground under it fades what
  is behind it. A colour says one thing only: blue is a tap and red a danger. Over the field: the pins (the pages pinned in the Library, All pages, Recent) while the field is in use and
  empty; Thinking while the app decides; one line of what happened, with Undo after a change of the layout. The pins
  rise in over 200 ms as the field takes focus and fade out after it. The bar never hides on a scroll, on a list or
  on a page (2026-12-10): a list scrolls under its glass to the list's own bottom inset, and a page to the free end that
  the app sends it.
- Focus on the empty field of a screen that shows no page (Home, Recent, All pages, the Chat tab) opens the search at
  once, with no words: the three newest chats of Recent under "Chats", in the rows of the search, with no page. The pins
  stay over the field and lead to the pages. Words filter as before, and Send still sends them to the agent. Send is
  the one way to send: the Ask offer over the words went on 2026-12-10. Leaving the empty field closes the search. A drag of the list keeps the
  keys up while it has no words, so it does not close. Back to a screen that an action left with the field in use, iOS
  gives the field its focus again with no touch; a focus within a second of that return does not count
  (`barBackAt`), so Back never opens the search or the keys by itself. On a page (an open page or a page tab) the field
  shows the page chip, and with the chip the words are a question about the page: no search opens, and the page stays
  in view, as the chip says where the words go (2026-12-11, by Steve Krug; until then words searched there too, under
  the chip). After the x of the chip the words search, as on each other screen. Words search only on the screen
  where the person typed them: any way off that screen clears them.
- Words alone on Home, a page, All pages or Recent go first to the one call of the bar (below). Words in the
  chat, and words with files, go to the agent at once. An agent of a company takes files only where its Mac says so
  (`direct_files`, at most 4 in one message, `home.spaceFiles`); elsewhere the bar says so and keeps the words.
- A send from the bar that ends at the agent (`toAgent`) starts a new chat, with or without files (`startChat`,
  `afterStart`). The chat does not open: the bar stays, empty and in use, and a toast over the field says
  `Sent “<first line>”` (or `Sent your file(s)`) with Open, which opens that chat (`startedChat`, `openStarted`).
  So a person can start several chats in a row. The toast stays while the person types the next words, and goes
  after 10 seconds, at the next Send, or with another line of the bar. A share still opens its chat. On a Mac of an agent of a company the words go as
  `POST /v1/team/rooms/<room>/directs/<agent>/messages` with `thread: "new"`, after one upload for each file, which the
  message names in `files`. The Mac answers the new chat and the message as the chat shows it, so the chat opens
  with no read of the companies after that one request. The title of the chat is the first line of the words; for files alone it is `Photo` when all
  are pictures, else the name of the first file. A page names itself by one plain line after the words (`aboutLine`). A
  Mac that lists no chats (`direct.thread === ''`) takes the words in its one chat with the agent. A failed start keeps the words and the files in the bar and says so. The fixture's agent
  does not answer. Still in the one chat of the
  agent, as `main`: the words of a `coconut://ask` link of a page (`actOnPage`) and a typed reply in that chat.
- A page: the page to the foot of the screen, with the bar over it. Words there name the page to the agent with one
  plain line after them, `(The person was looking at the page "<title>", key <key>, written by <agent>.)`
  (`aboutLine`); the person's bubble shows only the words with "About: <title>" under it (`aboutOf`), and a tap on that line opens the page.
  A tab that shows its page is a page in the same way (`shownPage`). The page's own
  bottom company decides whether its last line can scroll clear of the bar.
- The page chip: while the field has focus or holds words on a page, the first chip over the words (`PageChip`), in
  the row of the file chips and of their shape: the page's symbol, its title on one line with an ellipsis, and its own
  x inside the chip, 6 points after the title and 18 from the edge as in a file chip, with a 40-point tap area. The chip never grows past the field. Home, Recent, All pages and the
  Chat tab show none, so it never meets the pins. With the chip, words go as before: the page names itself. The x (`aboutOffAt`, the route entry of that visit) makes the words generic, as from Home: no page,
  and the field says "Ask <agent>". A new visit of the
  screen brings the chip back; nothing is stored. On a page tab, the chip uses the title from the tab header.
  When a person opens a page from the Library, the chip uses the document title.
- All pages: the pages of the Library, the pinned ones first. Recent: the newest 20 chats, and nothing else.
  All pages has no count of its pages. A chat row copies the Messages list: a dot in the left padding when it is unread, the name in body
  semibold with the time at the right, and two gray lines of the last message (`ChatLine`). The two lines are gray on
  an unread row too (the owner, 2026-12-11), as in Messages and Mail: the dot, the wash of the row and the name say
  unread. No face.
- A swipe right goes back, as on every stack screen.

### Type and grid

The app has two weights, regular (400) and semibold (600), and four sizes: 28 for a title, 17 for text (body), 15 for
a second line (subheadline) and 13 for a label (footnote), all Exact roles, so Dynamic Type still counts; the lines of
28, 17 and 15 are on a step of 4 points. A heading of a native bar is drawn by UIKit. Company comes from one scale: 4, 8, 12, 16,
24, 32. Every screen has one left margin and one right edge of 24 points: a title, a row, a line of words and a section
head start on the left one, and a time and a control end on the right one. A time sits in one right column,
right-aligned with tabular figures. A row has no chevron, and a mark of unread is a dot of 9 points in the left margin. The bar
and the pins keep 16 and the glass floats in the margin. A control is never wider than the text column. A row is as
high as its words, with 16 points above and below; only a row someone taps keeps 44 points at least. 4 points separate
two lines of one row, 24 come between two groups and 8 after a section title. A sheet has its cards 16 points in and
their words 16 points in the card, at 32 from the edge as in Settings, a label over a card at the same 32, and 24
between two blocks. An empty state starts 120 points down.

What grows with the text size and what stops (the design audit of 2026-12-10). A title is the `title1` role, 28 at
the default size, so it grows as the body does. The dot of a row is at the middle of the first line of its title at
every size, as Mail sets it, also under a title of three lines. Chrome that floats over a screen grows one or two steps
and then stops, written `min(role, cap)`, as the words and the items of a UIKit bar do: the top row of a chat (Back,
the name of a group chat over its members in a capsule 44 points high, what the chat cost, the three dots) and the
symbol of every round control. So the row never covers the messages. The capsule of a group chat is a control for
the person who made the chat (the owner, 2026-12-11): a press opens Members, VoiceOver reads "<name>, members", and it
is glass as every control. For a member, who has no Members, it presses nothing and is flat: a capsule in the ground
of the screen. The name of a list row stops at 28, and its time, the preview of a chat and the gray line of an issue at 20, so the largest size breaks no word in the middle; the
dot stays 9 points and stops moving with the name. What the chat cost is the small glass control in
gray, beside the three dots in every chat; the cost under a reply, About and Not Delivered stay small lines and reach
a touch of 44 points past their words (`-exact-hit-slop`), down and into the margin, not up into the message. A sheet
has one head (`SheetHead`, `SheetAct`, `SheetName` in `parts.contract`): the button that closes it at the left, its
name in the middle, its action at the right; an iPhone draws the three in the sheet's own bar, and the other hosts
draw them as written. Every sheet says them in words (the owner, 2026-12-11): Cancel and Save (Edit message,
Rename), Cancel and Create or Save (a group chat), Cancel and Send (the Share sheet, which had an x and a check) and
Done (Cost, and Color of a chat). The action that confirms a sheet is its prominent button (the same decision). Done
of Cost and of Color is (`buttonStyle="filled"`, `SheetGo`: the prominent item of an iPhone's bar). Its fill is an accent of its own, the ink
in light mode and a gray (#636366) in dark mode, because UIKit and AppKit write the words of a filled button in
white, which the near white ink of dark mode would hide. Save, Create and Send are
not yet, and show as plain items of the bar: the prominent style belongs to a native button, a native button takes no
link, and a bar button of the release binary follows only a link (`goTo`). They can be once a binary delivers the
press of a bar button; a check drawn as a 36-point badge would work today, but it is a symbol and not a word. The
Cost sheet names no height, so an iPhone makes it as tall as what it says, up to the full height, where a long
breakdown scrolls (it stood at half the screen). That its sums are an estimate from list prices stands once, as its
last line. A card of rows in a sheet is a grouped list: a hairline between two rows, from the edge of the
words to the right edge of the card.

Shared parts (the design audit of 2026-12-13). What two screens draw alike is one part or one style of
`parts.contract`, so a change of the look is one edit: `ScreenTitle` (the title 1 of a screen), `SectionHead` (13
semibold in gray over a group), `SheetCard` (a card of rows in a sheet, on the fill that reads on the white of a
sheet) and `ListCard` (the same card on the ground of a screen: white, #1c1c1e in dark mode, as a group of Settings
stands on the grouped ground; the detail of the AI spend), `SheetField` (the one field of a sheet), `SheetDone` (the
prominent Done), `CostParts` (what a turn paid for by kind of token, in the Cost sheet of a chat and of the AI
spend), `NoteLine` (why a change did not go, over the field), `Retry` (a read that failed, with Try again),
`SpendRange` (Day, Week and Month) and `GroupName` (the words of the capsule of a group chat). The app has two
weights, so the totals of the AI spend are semibold (600), and the lines under the total of Finance are gray: one
number leads, as in Stocks and Wallet. A lesser action of a sheet is the small control (Open the chat, as Open on
GitHub). A reaction on a bubble keeps its 24 points and takes a touch of 44 (`-exact-hit-slop`). At an
accessibility text size the field of a chat says "Message" alone, since the two words break in two lines there. A
symbol beside words has the role of those words, so it grows with them (the chevrons of Settings, the signs of a
page row, of a background job and of Share); the six emoji of the reactions and the code for GitHub grow too.

Dark mode of the one bar and the page kit (2026-12-04, after Superhuman's "How to design delightful dark themes"):
three levels, and a nearer surface is never darker than the one behind it. The ground is #0f0f11, not pure black; a
list and a tile are #1c1c1e; the bar, a pin and a menu are raised
(#2c2c2e, or glass over it); the person's bubble is the deeper blue of a large fill (#0a6fe0, since 2026-12-11). The words are white at 90% and the gray words white at 65%. A large colour fill is deeper
than the iOS colour with the same hue (the Send fill #0a6fe0); blue words take the iOS blue
of increased contrast (#409cff), so they keep 5:1 or more on the raised level. The tokens are in `parts.contract`
(`ground`, `cardFill`, `raised`, `primary`, `quiet`) and in `page.css`.

### The one call of the bar: what the app does

The words go to `POST /v1/decide` of the paired Mac through the tunnel, as every other route (`decideWords` in
`app.ts`). The section "POST /v1/decide" gives the request and the answer. The app sends the sentence, the screen and the places, with `peek` false. Words over
1,000 characters, or a context over 32 KiB, go to the agent with no call. So do words that are surely for the agent
(`surelyAsk`): the keyword matcher of `layout-map.ts` finds no element and no operation in
them, and no name of a place holds a word of four letters or more of them. Only `open` and `layout`
change what the app does, so "hey" starts its chat with no call, and "bigger text" and "open the revenue page" still
go to the call. While the call or the start of a chat runs, the bar shows Thinking and Send waits.

What the app does with each answer:

| Answer | The app |
|---|---|
| `open` | Opens the page (`pin`, `page`) or the chat (`chat`) |
| `layout` | Changes the layout for the one part that the app changes: `text_size` bigger or smaller (the field `text`: smaller, bigger or biggest), and `reset_all` (the normal text). The new size shows at once: the step counts from the layout that the phone shows (`decideWords`). Then `saveLayout` writes that size as a value with `PUT /v1/arrangement`, and changes only its own field of the file as the Mac has it just before, so the other fields of `layout.json` stay. When the Mac does not answer that read, answers that it cannot read its file (`error`), or refuses the write, the size goes back, and the bar says why. Undo also shows the old size at once. Undo changes that one field back, and only while it holds what the phone wrote. Limit: an agent's edit between that read and the write is lost; there is no conflict check. A company without the ability `layout` keeps no layout on its Mac: the phone keeps it. It says "Changed your layout" with Undo for 10 seconds, and otherwise says that the one bar cannot change that part yet. |
| `ask`, `edit`, `choose` `unsure`, and any other answer (`answer` or `choose` `care` of a Mac before 2026-12-10) | The words go to the agent, as in the chat |
| `choose` `error` (the model gave nothing) | The app's own match: the keyword matcher of `layout-map.ts` for a layout change, else the words go to the agent |
| 401, 404, 503, any other failure, or no answer in 2.5 seconds | The words go to the agent |

The fixture answers on the phone, with no Mac: the keyword matcher of `layout-map.ts`, then (not for a question) a place whose name holds a word of four letters or more, else the agent.

What the prototype did that the one bar does not do: an answer that a model wrote into the page of the chat
(figures and a question of its own, `answer.mjs`); an edit of a page by a sentence with Undo; the look of a page by a
sentence (it needed `page_index.py` and the Library's `page.css`); the rows that typing showed (the `peek` call); the
companies and their menu. A question and an edit of a page go to the agent, which does that work in its chat.

## What was checked, and what was not

The records below are of their dates. Those before 2026-12-10 also name the questions to the person (blockers), their
page, their drafts and their widget, which the app showed then and no longer has (Photos, the last paragraph).

Checked by running. `app.ts` under bun against the fixture: every answer is exactly its declared shape, the sources
and their argument counts are the ones `app.contract` calls, and the behaviour holds (a red mark on the row of the first agent, seven
chats with the two unread ones first and then the newest, a muted unread chat of a state of the Mac with no badge
among the read ones, a message starts a chat, a second one waits for the next turn, Stop, an answered blocker, model and
effort, a new agent takes its letter). The check is a scratch script, not in the repository, which has no tests.

Checked by reading. The contract files against the tables of Exact (`kernel/tables/schema.json`: attributes, roles,
fonts, colours, button styles, symbols) and against idioms taken from its patterns and apps.

Built. Exact Build compiled the app on 2026-11-17 (build `166a3e29`): a 19.4 MB IPA, published with AppDrop from the
Mac that holds the update key (`npx appdrop links` there prints it). The first upload failed in the bake with 19
errors, because Exact Build compiles with the newest snapshot of its catalog, not the commit sent as `exact`. See Gaps.

Phase 2, 2026-11-24. `app.ts` under bun (scratch scripts again): the demo's chats, and a hand-made state of the Mac
with each kind of row (photos of one agent grouped, a new day and the New line, a draft blocker with its earlier choice,
a merge blocker, a failed blocker, background processes, a Library page, an attached image, a message from another agent,
quotes) and the rows a chat leaves out; a choice with Undo, a second choice refused, and a choice that cannot reach the
Mac, which says why after the Undo and the 25 seconds that a write waits for a connection; and the photos of a chat
from a stand-in tunnel and file system (the newest first, one per answer, a refused file, a copy kept from an earlier
launch found without a download). The Contract compiles with the pinned Exact, and `app.ts` passes `tsc --strict`.
The local web host showed the demo at 390 by 844 points, light and dark: the day pill, the New line, a photo row and the
viewer, the draft blocker with Send and Discard, a blocker with its source, risk, preview and recommended option, its receipt
after a choice, a background process opened, and, with a temporary edit of the demo, the Undo row, a photo that loads
and options that wait for a preview.

Search, 2026-11-26. `app.ts` under bun against the fixture: "payout" finds the chat Payouts, its two blockers and four
messages, newest first, the second message of Payouts without its name; "PÁYOUT" and "ｐａｙｏｕｔ" find the same; a
lone accent, companies and a word that no text has find nothing. Against the service of this repository in fixture mode,
through a stand-in tunnel: the hits of the Mac and of the phone merge without a copy, Markdown leaves only its words, a
message that the phone does not hold comes from the Mac, and a hit in a chat that the phone does not show stays out.
The local web host at 390 by 844 points, light and dark: the field under the title, the three groups with the words in
bold, No Results, the box that leaves while the field has focus and comes back when it is empty, and a message and a
blocker that open their chat. The Contract compiles with the pinned Exact, and `app.ts` passes `tsc --strict`.
On Gianfranco's iPhone, build 35 showed a blank page for a search (#599). The search, run on Exact's the harness (the
pinned VM for macOS with `harden.js`, on an M1 Pro) over 2,233 messages like this Mac's: up to 59 ms in one turn,
and 364 ms over 6,699 messages with long replies. In turns, the longest turn took 8 and 14 ms, with the same rows as
before in 24 searches (accents, width, Greek, Japanese), and the demo answers the same under bun.

The coconut that waits, 2026-11-26. `loader.contract` writes each Track of `CoconutLoader.swift` as keyframes, with the
y1 and y2 of a key as its `cubic-bezier`. A scratch script played those keyframes against `Juggle.holes` of the Swift
file at 18,400 moments over 92 seconds, three throws that go wide among them: the dots stand at most 0.0006 of a coconut
from Swift's, and the pulse under Reduce Motion at most 0.005 of opacity from Swift's. The web host showed it at 390 by
844 points, light and dark, with a temporary edit of the demo (the photo of Payouts loads, the turn of Support writes):
the tile, the working line, frames paused at chosen times (`document.getAnimations()`), and Chromium's Reduce Motion,
under which the tile shows the still mark that pulses and the working line no coconut. The contract compiles with the 16
warnings of main and no new one, and `app.ts` passes `tsc --strict`.

The queue, 2026-11-26. `app.ts` under bun (a scratch script of 42 cases): the two queued messages of the demo's Support
with their places and menus; a move up and back, the same move asked twice that moves once, an edit (blank words
refused, the first line as the row), Send now (refused for a message that the turn cannot take), Remove (refused for one
that the turn takes), a message queued while the agent works, and Send to a new agent, which makes a chat with the
words and drops the row. The overlay: each change shows at once, a change of another chat or of another resource
changes nothing, and an answered or a refused change shows the Mac's answer. A hand-made state of the Mac: a chat that holds, a queued
message, one that the turn takes with its file (no row of the chat), a send on its way, three in the working line, and
no Send to a new agent in the chat of Coconut. The Contract compiles with the pinned Exact, with four new warnings: three
uses of symbols that the web host does not draw (Gaps), and a time from `performanceNow()` kept in a write, as Send
already keeps one. `app.ts` passes `tsc --strict`.

Edit draft, 2026-11-26. `app.ts` under bun (a scratch script of 18 cases): the demo's draft blocker of Payouts keeps an
edit and still waits with Send and Discard, and another chat or a blank To or message is refused. Against a hand-made
state of the Mac with a stand-in of the tunnel, Save sends one POST with the revision that the person saw and the
channel as it was, adds a Subject only when one was written, and Send then names the new revision and hash; a refusal
of the Mac (409) answers its words, and a blocker whose choice waits for its Undo takes no edit. The web host showed it at
390 by 844 points, light and dark: Send, Edit and Discard on the blocker, the sheet, Save held while To is empty, and the
blocker with the new message after Save. The Contract compiles with the 20 warnings of main and no new one, and `app.ts`
passes `tsc --strict`. A fix of the same day: Save named the revision of the newest state, not the one that the
sheet opened with, so an edit replaced a draft that the agent changed while the sheet was open. Now Save names the
revision of the open, and the demo refuses in the same way. A scratch script under bun showed it: the demo and a
stand-in Mac refuse a Save after a newer revision, and the newer draft stays. The Contract compiles with the pinned Exact
(`contract build`, built from source) with the 20 warnings of main and no new one, and `app.ts` passes `tsc --strict`
with the generated types. The view path has not run on the web host or a phone.

Answer and dismissal, 2026-11-26. A choice and the X named the revision and the hashes of the newest state of the
Mac at the send, so a choice on a blocker that the agent changed after the tap or before it approved content that the
person never saw. Now the view passes the revision of the blocker as it shows, a choice keeps it with the hashes of that
revision until the send, and the X names it too, as `DecisionCard` does. The demo refuses a choice or an X on a blocker
that changed. A scratch script under bun, against a stand-in Mac that copies the checks of `answer_native` and
`update_inbox`, showed it: on the old code a Send after a change was approved with the new revision and hash; on the
new code it goes with the seen revision, the Mac refuses it (409), the blocker shows the words, and nothing is approved.
An unchanged blocker is approved, Undo still sends nothing, and the demo still answers. The held choice is the whole
request of the tap, so a blocker that lost the option during Undo also gets the refusal of the Mac. Not covered: a blocker
that another client answered in words during Undo leaves the chat, and the refusal then has no blocker to show on. The Contract compiles with the 20
warnings of main and no new one, and `app.ts` passes `tsc --strict`. The view path has not run on the web host or a
phone.

Build 35 on a phone, 2026-11-26 (#599). Gianfranco saw "The connection to your Mac ended." for several seconds each
time he opened the app, and at times while he used it, and a message that a search found opened its chat at its end.
`app.ts` under bun (a scratch script of 23 cases, of which main fails 9): a socket that ends after its round read the
Mac leaves Home without a banner, and so do the relay's `mac_offline`, `host_reconnected` and `closed` on such a
session; a revoked pairing, a round that never read the Mac, a read that runs out of time and a socket that the relay
refuses after a quiet error still say why, and the next round that reads clears it. The blockers that a search finds, in
the demo and in a hand-made state of the Mac, name the row of their chat that shows them, and each message that it
finds is a row of its chat. The Contract compiles with the 20 warnings of main and no new one, and `app.ts` passes
`tsc --strict`. Not checked: the tasks `retryingNow` and `revealing` and the jump to a row, which run only in Exact
(the web host was not built on the shared Mac), so his phone checks them; and why the socket ended while he used the
app.

Mark as done from a hold, 2026-12-02. On the web host's demo, as Manager in a phone's viewport, light and dark: a
right-click on a blocker of Ship, Grow and Support opens Mark as done and Won't do by the row; each closes the menu,
takes the row away and lowers the badge at once, and Ship with both blockers closed has no badge. On a fresh Ship, a Won't
do made to fail (a temporary edit, since removed) brings the row back, keeps the badge at 2 and shows "“Decide the
next Discover experiment” is still open. Your Mac is not connected." over the list, gone after 6 seconds. The contract test holds two rows of Ship and closes both. `bun exact.mjs verify`:
the 14 tests pass, the contract has 0 findings, and its 193 problems and the compiler's 18 warnings are main's. Not
checked: UIKit's menu on a phone (Exact's iOS build needs Xcode 27.1, and the shared Mac has 26.6), a close through a
live Mac, and a refusal of the Mac.

Not done:


- No run on a phone by an agent. A photo from a file of the Mac and an answer to a blocker on the Mac are checked with
  stand-ins only, until a phone takes the update.
- The web host ran for phase 2, for the search and for the coconut that waits; its toolchain was deleted after
  each.
- The search field of the phone is UIKit's search controller under the large title, and the web host draws a plain
  field. On iOS 26 the field moves over the keyboard with a close button while it has focus (build 35, #599). The
  symbol of a blocker row draws only on Apple.
- The juggle has not run on iOS. Exact's lowering to Core Animation (`host/apple/src/svg_lower.rs`, `SvgScene.swift`)
  was read for what it uses: a translate in percent resolves against the box, a `step-end` opacity becomes linear keys,
  an iteration count of 0.476 and a delay below zero carry over, and the animations of a list become tracks in its
  order, so the later of two on one property wins while it plays.

Live checks of 2026-11-30. The data module ran in Bun against a local Coconuts service with the fixture provider and a
temporary data folder. A dev-only copy of `app.ts` (`exact/.exact/live/make-harness.py`, ignored by git) puts plain HTTP
in place of the relay; `exact/.exact/live/live-check.ts` drives it. Each row is a real answer of the service:

| Part | Proved |
| --- | --- |
| Arrangement | GET and PUT `/v1/arrangement` answer 200; four changes in a row land; "The last tab stays."; the file is `layout.json` in the folder of the Coconut agent and is the same after a restart |
| Older Mac | A service of `origin/main` answers 404 to GET and PUT; the app keeps the phone's copy (`old`) and the change |
| Inbox | Later moves the blocker to the end; Undo restores the order; Dismiss and Undo bring it back as pending; an option is `executed` after the 10 s Undo; Reply in chat with the About line is `replied` |
| Ask Coconut | The send answers with the task id; the first answer line is the agent's text; a hand-off gives "Passed to Lin." and opens Lin's chat; the task of the hand-off has `source_task_id` and `parent_task_id` of the sent task, and the message has `recipient_bot_ids`; the main chat shows the hand-off row |
| Delivered and Read | A message sent while a turn works is held ("Delivered"); after Stop it stays "Delivered"; a held message that the next turn takes is "Read" once the agent answers |

A held message needs a turn that takes time, and the fixture answers at once, so that row used a scratch copy of the
service whose fixture turn waits 12 seconds. The hand-off needs an agent named Lin, so the check renamed the first
agent. A page row needs a `document` message, which the fixture does not post, so it is not proved live.

No demo, 2026-12-10. `bun exact.mjs test web`: 38 of 41 pass, one is for iOS only and two are for verify only (the
new test is the unpaired phone). `bun exact.mjs verify` on the web host: the tests pass, with 72 findings (70 before). The count
moved because a reload now stays in the fixture, so the check at the largest text size reads the screens of the app
and no longer the pairing screen. With `COCONUT_FIXTURE=0` the three tests of the pairing screen pass and the 33
tests of the fixture fail: a build without the setting does not read the fixture, also with `fixture` kept as true. A
plain `web-build` has the setting empty. Seen on the web host at 390 by 844 points: the pairing screen has no "Try the
demo", and Settings of the fixture says "Your Mac" and "Not connected". Not checked: a phone, the Mac app, and an
update over the air on a phone that keeps an answer of `loadSaved` from before the field `fixture`.

The alert at the top, 2026-12-14. On the web host at 390 by 844 and 1280 by 900 points, light and dark, and at the
largest text size: the top priority on Finance, Chat and Home of the one bar, and its issue from a tap; with the
connection held as lost in a scratch copy (the fixture has no Mac), "Not connected to your Mac" after 5 seconds and "No
internet connection" with `prefer online false`. `bun exact.mjs test web`: 89 pass. `bun exact.mjs verify`: 63 findings
(55 before), none on the alert itself. The alert takes 60 points, so other rows of a list lie under the field of Ask
at the end of a test, and at the largest text size the AI spend of Finance reaches that field and the page of a tab
with no page gets no height. `contract verify` runs the two tests of the lost connection, and they pass; the two tests
of the AI spend that answer a source fail there before and after. Not checked: an iPhone, an Android phone, the Mac
app, GitHub itself (the search, a rate limit, a 401), and `onLine` on a device.

## Build

Exact Build compiles in the cloud and returns the diagnostics of the compiler as JSON. Do not build Exact hosts on the
shared Mac (`bun exact.mjs share`, `ios`, `mac`, `web`, `verify` and `setup` build Rust and Xcode workspaces).

```sh
C=88fa1f1818895e776f6268caa9503b89ddf2e97b
H="Authorization: Bearer $(cat ~/.exact-build-token)"     # never print it, never run with set -x
# -h follows links, and .exact/checkout links to all of Exact, so leave .exact out
tar -czhf /tmp/coconut-exact.tar.gz --exclude ./.exact -C exact .   # 0.2 MiB; app.contract at the root
ID=$(curl -sS -X POST "https://exact.appdrop.app/build?exact=$C" -H "$H" -H 'Content-Type: application/gzip' \
  --data-binary @/tmp/coconut-exact.tar.gz | python3 -c 'import json,sys;print(json.load(sys.stdin)["id"])')
curl -sS "https://exact.appdrop.app/$ID/" -H "$H"          # status, steps with times, diagnostics {file,line,col,id,severity,message}
curl -sS -o Coconuts.ipa "https://exact.appdrop.app/$ID.ipa" -H "$H"
npx appdrop Coconuts.ipa                                    # prints only the share link; keep the update link private
```

The budget is 15 minutes of worker time an hour, 60 a day, 4 hours a week and 4 builds at once; `GET /usage` shows it.
`base=<id>` reuses the binary of the last successful build of the same app when no native code changed, which Exact Build
says takes about 4 seconds. Fix what `diagnostics` lists and build again.

AppDrop signs each copy with the Apple ID of the person and gives it a bundle id with a suffix. A copy gets no push from
the Coconuts server and no app extensions (share, notification service, widgets). TestFlight stays for the real app;
AppDrop is for previews.

### Android

Build in `exact/` with the same Exact commit and patches as the Apple builds. Use JDK 21 for the release check
of native modules on Android 16. Set `EXACT` to a clean copy of the pinned SDK, apply
`.github/exact-patches/*.patch` there once, and run
`bun "$EXACT/scripts/exact.mjs" setup --check --platform android`. The Android frame patch lets a page open from
the app's own files. The page itself still runs in the sandbox inside that file. A hardware layer keeps
the local page visible while the keyboard moves. The file viewer opts into window positioning so
Android places text selection controls and accessible HTML links where the file appears. Closing a
focused viewer returns focus to the reader and leaves the chat keyboard closed.

The editor patch keeps multiline fields in the app in
landscape and lets a tap focus an editor in the open dialog. Fields behind the dialog stay out of reach.
A hardware key can move focus only to an editor on screen. A field scrolled out of view while typing keeps its focus.

The pinned Android host draws its tab accessory under the tabs. The app lifts Ask by the 80 dp that the
host already reserves for them. Remove this translation when the pin includes expo/exact#3860. In a chat,
Android Back keeps unsent words with that chat in memory until the app exits or the phone is unpaired.

Use the same upload key for every build of one app ID. Supply `EXACT_KEYSTORE` (a path outside the repository),
`EXACT_KEYSTORE_PASSWORD`, `EXACT_KEY_ALIAS` and `EXACT_KEY_PASSWORD` from a secret store. Without these settings
Exact signs an APK with a debug key and Android refuses the update. Raise `EXACT_BUILD_NUMBER` for each beta.

```sh
EXACT_UPDATE_TRUST=production sh ../scripts/exact-own-id.sh android --release --no-install
apk=target/android/app/outputs/apk/release/app-release.apk
apksigner verify --print-certs "$apk"
adb -s "$ANDROID_SERIAL" install -r "$apk"
```

Compare the signing certificate with the previous release before installing. An update keeps the pairing.

The APK takes signed updates (`deploy.store.android` is `"A"`), as the iPhone and Mac apps do: `exact-updates.yml`
publishes each compatible change of `exact/` on `main`, and an installed app takes it without a new version code. A
change of native code (a grant, a package, a Kotlin or Rust change) still needs a new build. A build that starts a new
stream sets `EXACT_UPDATE_GENESIS=1` and a new `EXACT_BUILD_NUMBER`, and its receipt replaces the asset of the
pre-release `exact-android-receipt`, which the workflow reads:

```sh
EXACT_UPDATE_GENESIS=1 EXACT_BUILD_NUMBER=<next code> EXACT_UPDATE_TRUST=production \
  sh ../scripts/exact-own-id.sh android --release --no-install
gh release upload exact-android-receipt --clobber target/bake/*/*/production/android-aarch64-linux-android.build.json
```

Then run `exact-updates.yml` with `push` once: it starts the stream of the new binary.
Native libraries can contain absolute paths to the sources and generated JavaScript. For a shared build, use
directories without private names for the app, the SDK and `CARGO_HOME`, then inspect the APK before sharing.
The default APK is for arm64. The Gradle lock and verification files pin the native libraries.
`google-services.json` is the Android Firebase client configuration. It gives the app no server credentials.
It names the package and the Firebase project of one company, so the committed file is a stand-in of the example
company with no project behind it. A company keeps its own `google-services.json` next to its company file, and
`scripts/exact-own-id.sh` puts it in place for the build, with the id of the company in `app.json`
(`bundle_ids.exact`, [company.md](company.md)). An Android build of a company without that file fails with one line.
Android uses the registration token from `@exact/push`. Settings can also request a subscription on a phone
that already grants permission. A Mac that supports Android advertises `fcm` in `GET /v1/push/config`. The phone
uses the relay's project number to request a Standard Play Integrity proof. The proof covers the challenge,
installed package, pairing ID, encryption key, environment and FCM token. Without a verified route the app
shows the reason in Settings.

FCM carries the sealed envelope as data. On a wake, the phone checks the expiry and authenticates the message
with the paired Mac's sender key before showing a local alert through `@exact/notifications`. If the pairing
changed, the phone drops the alert. Tapping a valid alert opens its chat.
See [Android notifications](../relay/README.md#android-notifications) for relay setup.

### Build for your own phone

A build installed by cable is signed by your own Apple team, so it needs a bundle id of that team. Exact reads the id
only from `app.json` and has no setting for it (a variant only adds a suffix to the id). `app.json` holds the id of
the example company. `scripts/exact-own-id.sh` puts the values of your company ([company.md](company.md)) in their
place, or the id of `COCONUT_EXACT_BUNDLE_ID` when you set it, runs `bun exact.mjs` with your arguments, and puts
`app.json` back after the build, also after a failure or Ctrl-C. It does the same with the relay in `app.ts`: without
a company file the build names the relay of the example company, which does not exist, and cannot pair.

1. In the Apple Developer portal of your team, register an App ID such as `com.example.coconut` with Push
   Notifications and App Attest. The app's grants need both, and a team wildcard profile allows neither.
2. Make a development profile for that App ID that includes your phone, and install it (Xcode does both).
3. Set up Exact as in this file (the pinned commit, `bun exact.mjs setup`).
4. From the repository root, run:
   `COCONUT_EXACT_BUNDLE_ID=com.example.coconut DEVELOPMENT_TEAM=<team id> sh scripts/exact-own-id.sh ios --device --phone "<phone name>" --extensions none --run`.

Do not commit while the build runs: `app.json` holds your id until it ends, and `app.ts` the relay of your company
file. A killed shell (`kill -9`) cannot put the files back; then run `git checkout exact/app.json exact/app.ts`.

The app pairs with a Mac through one relay, and both must name the same one. To pair your build with a Mac of an
existing deployment, your company file needs the `relay.url` of that deployment: ask who runs it.

What follows the id, and what does not:

- Exact derives the App Group, the data folders and the update store from the id. Your build is a second app on the
  phone, with its own data, so pair it again. Over-the-air updates of the TestFlight app (`com.acme.coconuts`) do not
  reach it.
- The relay refuses the build: its App Attest names your team and id, and `relay/wrangler.toml` admits only
  `com.acme.coconuts` and `com.acme.coconuts.exact` of team `APPLE_TEAM_ID`. The app then registers its token with
  the Mac with no relay route (`relayOrDirect` in `exact/push.ts`).
- A Mac sends nothing to a token without a route. Since 2026-12-05 a Mac has no path to Apple of its own (no APNs key,
  no `apns-provider`). A cable build has a development token and no route, so no notification reaches it. The Mac
  keeps the token. The Mac logs one line when the phone registers, and its `GET /v1/push/config` adds `route`
  and `direct` (both false), so Settings says that notifications do not reach the phone. Use a
  build that the relay admits.

The Mac app, since 2026-12-01: `host.macos` is in `app.json`, and `bun exact.mjs mac` builds the same app for a Mac
(checked on a Mac with Xcode 27.0: it opens on the pairing screen, and the demo loads). The workflow `Exact Mac app`
(`.github/workflows/exact-mac.yml`) makes the build to hand out: Exact's `release` signs it with the Developer ID
Application certificate, notarizes and staples it, and the artifact `coconut-exact-mac` holds `Coconut.dmg` and
`Coconut.zip` for `npx appdrop Coconut.dmg`. It is the window only, with the layout of the iPhone: it pairs with the
Coconuts of a Mac as the phone does and installs beside the Swift app, which keeps the service, the login items and
the menu bar until phase 5. `deploy.store.macos` is `"A"`, so the Mac app takes the updates of `push` over the air, as
the iPhone app does (Hot reload). The build starts its own stream, and the artifact `coconut-exact-mac-receipt` keeps
its receipt. Native code and a new grant need a new build. The workflow keeps a cache of what depends only on Exact
(Numbers). Not checked yet on a Mac: the first build with a store and its first update.

### Share sheet (iPhone)

`share_target` in `exact/app.json` lists Coconuts in the iOS share sheet. Text, links, pictures, videos, audio, PDFs, text
files, zip, JSON and CSV from any app land at the route `/share`. The share extension (`PlugIns/ExactShare.appex`, id
`com.acme.coconuts.share`) links no Exact runtime: it writes the share into an inbox in the App Group and the app claims
it. The route shows the words to edit, the files, and a picker when the company has more than one agent; Send starts a new
chat with the files, as the Send of the bar does. The extension needs the App ID `com.acme.coconuts.share` with the App
Group `group.com.acme.coconuts`, a profile for it (`EXACT_IOS_SHARE_PROFILE`), and a new TestFlight binary (a new
extension cannot ship as an update). The app gets the App Group only for the inbox: the pinned Exact writes the group
to the app as `ExactShareGroup` (`host/apple/extensions.mjs`, `shareInfo`), and only `ExactAppGroup`, which a widget or
a Live Activity gives, moves the app's stores into the group (`WidgetContainer.swift`). So the share sheet moves no
files or kept states, and the file lock behind `0xdead10cc` (above) stays out of the group. Words that did not go wait in `shareKept`; the files do not, because their tokens end with
the launch. Cancel, Send and a row of the picker are links that `goTo` takes (`/do/share-cancel`, `/do/share-send`,
`/do/choose-share-to`); until 2026-12-11 nothing took them, so none of the three acted. Not checked yet on an iPhone:
the sheet with these three, and a share that starts the app cold with the tab bar, which `tabKept` may send to Finance
(a test that starts at `/share` shows Finance).

### TestFlight for the Exact app

The workflow `Exact TestFlight` (`.github/workflows/exact-testflight.yml`) builds the iPhone app under
`com.acme.coconuts` and uploads it to the App Store Connect record of the Swift iPhone app (`app_store.app_id` of the company file). It has
not run yet.

- The ids. The app is `com.acme.coconuts`. Exact derives the others from it: the notification service
  `com.acme.coconuts.notifications`, the widgets `com.acme.coconuts.widgets` and the App Group
  `group.com.acme.coconuts`. While the app has no widget, the build uses neither the widgets id nor the App Group,
  and Exact ignores the widgets profile. `app.json` keeps the id of the example company, and `scripts/exact-own-id.sh` puts
  the id of the company in its place for the build only (`COCONUT_EXACT_VARIANT=phone`). The Mac build has `com.acme.coconuts.exact`.
- For testers. TestFlight updates the Swift app to the Exact app. Each tester pairs again: the Exact app keeps its
  pairing in its own store, not in the Keychain items of the Swift app. The Swift widgets and the share extension go
  away, because the Exact app has neither.
- Exact signs the IPA itself (`ios --device --archive`, with `EXACT_IDENTITY` and `EXACT_PROFILE`). The cloud signing
  of `testflight.yml` needs an Xcode archive, and Exact makes none. So this job needs its own certificate and profiles.
- The build number is the highest one in App Store Connect plus one (`scripts/testflight.py next-build`), and the
  version is the UTC date, as in `testflight.yml`. Both workflows use the concurrency group `testflight`, so they never
  upload at the same time. After the upload, `appstore.py processed` waits until Apple has processed the build, and
  fails the job when Apple marks it FAILED or INVALID. Only then does the job keep the receipt.
  `EXACT_NON_EXEMPT_ENCRYPTION` is `false`, so App Store Connect asks no export question. The app has its own code
  for X25519, ChaCha20-Poly1305, SHA-256, HMAC and HKDF (`exact/crypto.ts`), and Exact checks updates with Ed25519.
  Each one is a public standard, and no algorithm is proprietary. Apple asks for a document for such an app only
  when it is on the App Store in France, so a TestFlight build is exempt. Before a release on the App Store in
  France, get the French declaration or move that code to CryptoKit, and review this value after each new use of
  cryptography. A yearly self-classification report to the U.S. government is a separate duty of the team.
- The binary starts its own update stream (`EXACT_UPDATE_GENESIS=1`). The artifact `coconut-exact-testflight-receipt`
  keeps its receipt. `push` of `exact-updates.yml` builds with the same id and reads the newest such receipt, so the
  first push after a TestFlight build starts that binary's stream. AppDrop binaries of `com.acme.coconuts.exact` are
  on other streams, and `push` no longer reaches them.
- A limit of the updates: a new TestFlight binary starts at sequence zero, also when its stream already has a head
  from an earlier `push` (code that changes no native part keeps the compatibility id). The binary can then take that
  older head and run older code than it brought, until the next `push` publishes the current code.
- The build keeps a cache of what depends only on Exact, so a run after the first one compiles little (Numbers).
- `xcrun altool --upload-package` uploads the IPA with the App Store Connect API key. The job changes no TestFlight
  group and writes no "What to Test" text.

Before the first run, a person with the Admin role does these steps once. "Code" means that the code shows the need.
"Assumption" means that I did not check it.

1. Developer account: the App IDs of team `A1B2C3D4E5`. `com.acme.coconuts` exists (the Swift app) and needs Push
   Notifications, App Attest and the App Group `group.com.acme.coconuts`. Code: the grants `device.push` and
   `device.attestation` in `exact/app.ts`, and "Build for your own phone". `com.acme.coconuts.widgets` exists (the
   Swift widgets) and needs the same App Group. `com.acme.coconuts.notifications` is new (the Swift notification
   service is `com.acme.coconuts.notification-service`) and needs the same App Group.
2. Developer account: make an Apple Distribution certificate, and export it with its private key as a `.p12`. Code:
   Exact signs with an identity in a keychain. Assumption: the cloud-managed certificate of `testflight.yml` cannot be
   exported.
3. Developer account: make one App Store profile for each App ID, all with that certificate: "Coconut Exact App
   Store", "Coconut Exact Notifications App Store" and "Coconut Exact Widgets App Store". Make a profile again after a
   change of the capabilities of its App ID. Code: Exact refuses an app profile without `aps-environment` or App
   Attest, and finds the profiles of the extensions in `EXACT_PROFILE_DIR`.
4. App Store Connect: nothing. The record of `com.acme.coconuts` exists (`app_store.app_id`). Code: `altool` uploads to the
   record of the bundle id.
5. App Store Connect: an internal TestFlight group with automatic distribution gets the build. Assumption: the group
   of the Swift app does this.
6. GitHub, environment `mac-release`: add the secrets `IOS_DISTRIBUTION_P12` (the `.p12` in base64) and
   `IOS_DISTRIBUTION_P12_PASSWORD`. Add the three profiles in base64: `EXACT_IOS_PROFILE` holds "Coconut Exact App
   Store", `EXACT_IOS_NOTIFICATIONS_PROFILE` holds "Coconut Exact Notifications App Store", and
   `EXACT_IOS_WIDGETS_PROFILE` holds "Coconut Exact Widgets App Store". The job uses the existing `ASC_KEY_ID`,
   `ASC_ISSUER_ID` and `ASC_KEY_P8`.
7. Relay: nothing. `APP_BUNDLE_IDS` in `relay/wrangler.toml` admits `com.acme.coconuts`, and the app sends the id of
   the installed binary (`pushSubscription().apple.appId`). The relay already sends to the topic `com.acme.coconuts`
   for the Swift app.

What such a build has, and what to expect on a phone:

- The notification service. It opens each notification that a Mac seals for the relay, and shows its real title and
  text. A tap opens the chat, at the reply when the notification names one (`navigate`). The workflow fails when the IPA has no
  `PlugIns/ExactNotificationService.appex`.
- No widget. The widget with the count of the inbox stays out until the pinned Exact keeps no file lock in the App Group: with it,
  iOS ended the app at each suspension (`0xdead10cc`).
- A Mac with a service from before `navigate` in sealed payloads sends none: the alert shows its text, and a tap opens
  the app where it was. The Mac gets the change with its next update.

What does not work yet:

- No Live Activity and no Home Screen widget.
- Apple has not checked the IPA: the iPad layout, the privacy manifest and the processing can each refuse the upload.

## Hot reload

The target of Exact is 100 ms from saving an edit to seeing it, on the web host and the simulator. `app.json` sets
`dev.rebuild.typescript` to `save`, which is the default. Three loops exist; only the second was timed (Numbers):

1. Web host (`bun host/web/dev.mjs`, or `bun exact.mjs web`): the fast one. It needs the Rust toolchain and a compile, so
   it needs a machine with 10 GB free. `scripts/agent.mjs` takes screenshots of it.
2. Updates to a phone, over the air: the workflow `Exact updates` (`.github/workflows/exact-updates.yml`). `build`
   makes a release binary with an update store on GitHub's `xcode-27` runner (an IPA in the artifact
   `coconut-exact-ipa`, which goes to AppDrop with `npx appdrop app.ipa --update <link>`) and publishes nothing.
   `push` publishes the Contract, the assets and `app.ts` to every installed binary that can take them, which takes
   them the next time the app comes to the foreground (`deploy.activate` is `immediate`) and no request runs: the app
   starts no read while an update waits, and a launch boots one that could not apply; `check` prints what `push`
   would publish and publishes nothing. `deploy` runs Exact's `deploy --yes` for each stream, for the case where
   `push` refuses a stream and says "run deploy": the head of a stream names the app, so after a change of the app's
   name `push` no longer admits it, and a new binary does not help, because it joins the same stream. `deploy-check`
   prints the table of `deploy` and publishes nothing: run it first. A stream is one binary's line of updates (a compatibility id), and the
   compatibility id depends on the app id, so all three actions run with the id of the TestFlight binary. The first push
   after a TestFlight build starts the stream of the new binary from its build receipt (the newest artifact
   `coconut-exact-testflight-receipt`), and later pushes find it on the origin. Its first update reloads the app once,
   as every update does, so the build leaves that to the next push and a first launch can pair undisturbed. A binary
   built before a grant cannot take a module that declares it, so it keeps what it has: since 88fa1f18, Exact's `push`
   leaves a stream that provably needs a new binary as it is (LLP 1156.006.000 D25), so Coconuts' patch for that is
   gone. The Mac app keeps the id of `app.json`, so `push` and `check` run a second time with that id and the newest
   `coconut-exact-mac-receipt`, only for macOS streams. CI applies `.github/exact-patches/push-dry-run.patch`, the dry
   run of `check`, and `push-platforms.patch`, which keeps the Mac run from the old AppDrop iPhone streams of that id
   (`EXACT_PUSH_PLATFORMS`); when `EXACT_COMMIT` moves, check
   that it applies. `skip-renamed-head.patch` (`EXACT_PUSH_SKIP_RENAMED_HEAD`) lets `push` leave a stream whose head
   names the app by an older display name as it is, instead of refusing the whole push: the binary behind such a head
   cannot take the update either, and a new binary starts a new stream. Any other head that does not admit still
   refuses the push, and the run still fails when no stream can take the update.
   Icons: a system symbol and an SVG path icon go over the air. Exact records only whether the app has any icon with
   `fill-rule="evenodd"`, and a binary takes no update that changes this. `assets/icons/tray.svg` and `pages.svg` are
   such icons since build 41, so do not remove the last one. A raster icon that is new or changed needs a new binary.
   The channel is `"appdrop"`, AppDrop's origin for the key. The private key is the secret `EXACT_SIGNING_KEY` of the
   environment `exact-updates`, and on the Mac that made it `~/.config/exact/keys/coconut.pem`; the public half is in
   `app.json`. Exact Build cannot make such a binary: it builds development binaries, which never check the channel
   of `app.json`, and a release build of this Exact needs Xcode 27.1, which this Mac lacks (26.6).
3. Rebuild and `npx appdrop --update`: a build of about 4 seconds with `base`, plus the upload and the install.

## Numbers

Measured on 2026-11-17 with snapshot `exact-2026-11-14T0909Z`:

| Build | Worker time | Wall time | Steps |
|---|---|---|---|
| First successful build | 33.7 s | 86 s with polling and the IPA | cache restore 4.3, cargo 12.8, swift 6.5, package 7.1 |
| Rebuild with `base=<id>`, same code | 6.6 s | 11 s with upload and IPA | |
| A build that fails in the bake | about 7.5 s | 10 to 20 s | free for the first 30 minutes a week |

An update over the air (loop 2), measured on 2026-11-19 with the update that added Working and Idle: 14 minutes from
`gh workflow run` to the publish (the publish itself took 18 s), then it showed on Gianfranco's iPhone within a minute
of opening the app, without a relaunch.

On 2026-12-04 a cold `push` spent 40 s on the checkout of Exact, 533 s on `setup` and 14 minutes on the release build
of push's own tools (`exact-bake` and `exact-js-bake`), before a bake of about 16 s and a publish of about 8 s. Since
then the workflow keeps those in a cache keyed by `EXACT_COMMIT`, the patches, Xcode and Bun, and skips `setup` when
its check passes. A warm run of the workflow takes about 2.5 minutes: on 2026-12-10 the runs that passed took 130 to
160 s from their start to their end. The first run after a bump of `EXACT_COMMIT` is cold and saves the cache.

A build of a binary. On 2026-12-10 the TestFlight run 48488173854 took 40 minutes with no cache: 34 s for the checkout
of Exact, 384 s for `setup`, 1,607 s for the build, 86 s for the upload and 244 s for Apple's processing. In the build,
Exact's bake tool took 428 s (a release build that prints nothing), the Rust crates under the app 709 s, the Swift host
722 s and Exact's two Rust modules 285 s beside those two, then the `contract` and `exact-bake` tools that find the
Swift packages 282 s (a debug build that prints nothing), and the link of the app 107 s. All of it but the last
minutes depends only on Exact, not on the app.

Since then `exact-testflight.yml` and `exact-mac.yml` keep one cache each, and `build` of `exact-updates.yml` shares
the cache of TestFlight:

- What it holds: Exact's `target/` (the bake tool, the two tools, the modules), the Rust crates under the app
  (`exact/target/aarch64-apple-ios` and `balanced`; `aarch64-apple-darwin` and `release` for the Mac), the Swift host
  (`exact/target/apple-swift`), the Cargo registry and the Hermes bundles. It holds no bake, no built app and no IPA
  (`exact/target/bake`, `bake-compiled`, `clients` and `dist` are not in it).
- The key: the runner, Xcode, `EXACT_COMMIT`, the hash of the patches, and `host.ios` (or `host.macos`) of `app.json`.
  A key is saved once, by the first build that passes. A bump of Exact, a new patch or a new Xcode makes a new key,
  and its first build is cold.
- Exact itself comes from GitHub on each run and is never in the cache. Cargo and Swift decide by file times whether a
  kept build is current, and a fresh checkout has the time of the run on each file. So the job sets each file time of
  Exact to 2000-01-01, before the restore and before any build. This is true because the key names the commit and
  the patches: with one key the files are the same. For that reason the restore takes the exact key only. Do not add
  `restore-keys`: a cache of another Exact would pass for current.
- The files of the app get the time of the run. So each run bakes the plan, compiles the app's crate and the archive,
  and links, signs and packages the app again. Cargo checks each kept crate by its fingerprint (the compiler, the
  profile, the features, the crates under it) before it uses it.
- With a hit the job skips `setup` when `setup --check` passes for the platform. The check reads what the platform's
  build needs, and Exact's own `ios` and `mac` ask for no more. The rest of `setup` is for the web, Android and
  games. Without a hit the full `setup` runs.

Checked on a Mac on 2026-12-10 (16 cores, Xcode 27.2, the unsigned iPhone build of `build`, the caches packed and
unpacked with tar as GitHub does, Exact cloned again for each build): 314 s cold and 118 s warm, and the warm build
compiled one crate, `coconut-apple`. A warm build and a cold build of the same source gave the same Rust archive and
the same frameworks, byte for byte. So did a warm build of an older `exact/` with the cache of the newest one, against
a cold build of that older source, and its executable was the same too. Where an executable differed, it differed in
its UUID and in the Objective-C stubs of the linker, as two cold builds do. On that Mac the cache was 1.5 GB packed;
GitHub's has one module more (the Canvas module needs the Metal toolchain).

Not measured on GitHub yet: the first run after this change is cold and saves the cache, and the run after it is warm.
Expected for a warm TestFlight run: about 14 minutes, of which 5.5 are the upload and Apple's processing. The Mac
build was not run with its cache anywhere. `build` gets the Swift part only after the next bump of `EXACT_COMMIT`:
the checkout in the cache of `push` still has its old file times, and Swift takes a kept build only when the time is
the same.

On the web host a save reaches the screen in about 3 seconds (the plan rebuilt in 2.6 s, 2026-11-26). Not yet measured:
a `push --watch` update.

## Gaps found

- Exact Build compiles with the newest snapshot of its catalog, and the catalog lags main: on 2026-11-17 it listed main
  of 2026-11-14, and the build status said so in `sdk.note`. That snapshot refuses a Forma token name as a colour
  (`background-color="surface.card"`), and has no `"section"` style for `formatDay` and no `"month-day"` style for
  `formatDate` (`"medium"`, `"month-year"` and `"iso"` only). So the rows write the values of `app.forma` out. The
  binary that takes updates comes from the workflow `Exact updates` with the pinned Exact, which has `"month-day"`,
  so a date older than a week reads "Nov 10" again; an upload to Exact Build fails on it until its catalog is newer.
- Exact Build builds iOS only. The Mac app needs a Mac with Xcode and Rust (`bun exact.mjs mac`).
- Its manual lists `widgets`, `activities`, `intents` and `alarms` as `extensions`. The pinned Exact also has
  `notifications` (`host/apple/extensions.mjs`, `docs/recipes/notification-service-extension.md`) and `share`. Whether
  the cloud build includes them is unverified. The pinned Exact, and Exact's main of 2026-12-03, refuse a Mac build of
  an app that has `modules/apple/notification-service`, also with `--extensions none` (`host/apple/build.mjs`), so
  `exact.mjs` puts that folder in place for iOS only (above).
- The generated `exact/AGENTS.md` tells agents to run `bun exact.mjs share`, which builds natively and locally. On the
  shared Mac use Exact Build. Edits to that file need approval, which did not come, so the note is here.
- `exact/exact.mjs` tries the bun of this Mac (`/opt/homebrew/Cellar/bun/1.4.4`), then the one on the path. Its first
  run links the Exact checkout as `exact/.exact/checkout`: the one `EXACT` names, else `../../exact` beside the
  repository or its main worktree. To point a worktree at another checkout, set `EXACT` for one command.
- `symbol:sf/<name>` draws blank on the web host (a warning). Eleven are used: `cpu`, `brain`, `paperclip`,
  `circle.inset.filled`, `circle.fill` for the mark on a row of Home, `checkmark.circle.fill`, `xmark.circle.fill`, `chevron.down` and `arrow.up` for a
  background process, an Undo and a choice on its way, and `text.line.first.and.arrowtriangle.forward` and
  `arrow.turn.down.right` for the title of the queue and its Send now. The rest are roles, which every host draws:
  Move up and Move down use `send` and `download`, which are `arrow.up` and `arrow.down` on Apple.
- `preview.json` is a copy. An app folder cannot read outside itself, so it must be copied again when the fixture
  changes. The data module reads the fixture's `task_id` links, the phase, detail and `phase_started_at` of a working
  task (else its `updated_at`) and the bots with `chat_of`.
- The picker of the Swift message box (`NewChatBar`) lists the agents, then the agents of the companies that the person
  can write to (Juno), and ends with All agents, and the iPhone shows the box above the tab bar on every tab, with
  an agent and a suggestion of its own (`NewChatPlace`, `NewChatSuggestion`). This one lists the agents and ends
  with New agent, as asked; the app has no tabs or company chats yet. A message from Home always starts a new chat with
  the agent.
- The search tab went on 2026-12-04 with the tab layout. Since 2026-12-08 the bar searches: on Home, Recent and All
  pages, its words find chats and pages by name, and the messages that the phone holds (on a member's phone, the
  newest 50 of each chat and the ones that came after). The sections are capped and have no See All. The search does not fold accents and does not ask the Mac
  (`/v1/search`), as `OmniSearch` did. The Ask line at the field sends the words as Send does.
- The coconut of the working line stays 5 points at every text size, where Swift's grows with the text
  (`@ScaledMetric`). It stands 6 points from the phase, as the phase does from the rest of the line; Swift's row companies
  its parts by 8. While the agent writes, the line is about 2.8 points taller, as in Swift: the coconut is 22.8 points
  tall.
- Not ported: the slash commands (new, compact, stop, mute, archive, help; model and effort are the Model and Effort of the + menu), mentions, the access menu, link and GitHub previews,
  the schedule of a message, a pasted image in the message box or a composer (`AttachmentPaste`: Paste in the menu of
  the field on an iPhone, Command-V on a Mac), the fifth rule of `Attention.swift` (stale data, which a preview has none of). Of the chat:
  the zoom, swipe and
  share of the photo viewer, and the hold of a photo (copy, reply, reactions). Nor the hold anywhere of the
  Swift iPhone app (`HoldToAsk`), which opens the message box over the screen with a screenshot that rings the finger
  and sends the screenshot, a close-up of the ring and a quote that names the page and what the ring marks. Of the queue (`MessageQueue`):
  Up Arrow in an empty box, which edits the last queued message, the buttons that show on hover on the Mac, drag to
  reorder, the notice when the Mac refuses a change, and a blank chat taken again by Send to a new agent. Also the sections of the
  Swift app's Chats tab (`ChatList.sections`, `ChatList.tree`, `ChatListSection`), in one level with a title over all
  the chats of each (`ChatSectionHeader`) and no number of chats: Working first, with every chat that works or whose
  blocker waits for the person, then Pinned, which holds every chat that the person pinned with a swipe to the right on
  its row, Unread with every unread chat that is not pinned (`ChatList.unreadSection`), then a section for each
  agent, Coconut first, then Company chats, Other agents and the row Archived last
  (`ArchivedChatsRow`). A chat shows once: in Working while it works, else in Pinned, else in Unread until the person
  reads it, as in the Mac sidebar, else in its section (`ChatList.tree`). Archived opens its chats on a page of their
  own (`ChatSectionRoute`), so an archived chat shows only there. The Exact app still lists
  every chat in one list, the unread ones first, archived chats among the others, and its title Agents in place of
  Chats. The rows name a further chat of an agent after the agent and its own title (`Bot.listName`, from the Mac's
  `chat_of` and `chat_title`), which a section of an agent names by its title alone; the Mac sends `project_key`
  (coconut, the company) for the order of the sections. Also the buttons at the top right of the Swift app's
  Chats: Mark all as read (`MarkAllReadButton`, a read bubble while a chat is unread), the filter (`ChatsFilterMenu`), whose Unreads shows only Working, Pinned and Unread, and the grid of the agents that work (`ChatGridView`), which the Exact app
  has no deck for. Also the coconut of rows and buttons
  (`CoconutLoader` `.row` and `.button`): the Exact app has none of the rows and buttons that wait with it in Swift yet
  (earlier messages, an invite). Nor the white coconut of Swift's viewer: the Exact viewer opens only a
  photo that has loaded. Nor the microphone of a message box (`Dictation`, `ComposerDictationButton`), which writes
  what the person says into the draft: it needs `@exact/speech-recognition`, its grants `device.microphone` and
  `device.speech-recognition`, and a new binary, as the grants of attachments do. It would be the app's first device
  interface.
- A message of the person with only attachments and no words has no bubble in the chat, so the long press that edits
  or deletes a held message cannot reach it.
- A sheet that is open while the phone changes between light and dark keeps its old look until it opens again.
- The hand-off row shows in the chat of the agent that the Mac marks as Coconut. Another main agent's
  chat shows a hand-off as a plain message.
- The pairing code lives in the memory of the data module. An update that applies while a phone pairs reloads the app,
  which then shows a new code, and the Mac seals its setup for the old one; send the new code. Keeping the code in the
  Keychain until the phone pairs would end this.
- When the phone loses the answer to a Send that the Mac took, a second Send of that message can start a second turn.
- The recovery after a failed send follows the last Send of a chat, not each message.
- A change of the text size by the one bar does not change the text of a page that is open.
- A tall bar (several lines, a notice and the pins) can cover the last action of a long page.

## Plan for the rest

The former Swift app was 36,371 lines in `ios/Coconut`, 901 in `ios/Tunnel`, 207 in `ios/PushShared` and 4,652 in
`mac/Sources`. The owner deprecated it on 2026-12-02: each change of an app is built in `exact/` only. The tables below
name its parts as the parts to port.

### December 2026

The owner's goal (2026-11-26): by December 31 the Exact app replaces both Swift apps, the iPhone app first. Expo's SDK runs
on iOS and Android but not on the Mac, so React Native alone would leave the Mac app in Swift. On 2026-12-01 the owner moved
the iPhone up: "Let's switch by Dec 16. Or like asap." So the Exact app replaces the Swift iPhone app by December 16,
sooner once its parts are ready, and the Mac keeps December 31.

| Dates | Work |
|---|---|
| Nov 26–30 | Exact from the pin of Nov 17 to main, then a new binary from CI on the phones |
| Dec 1–6 | The rest of phase 2: editing, holding, `BotMentions`, `LiveView` and the chat's part of Not ported; the four tabs of phase 4 |
| Dec 7–12 | Phase 3, the rest of phase 4, and the widgets, the share extension and the notification service of the iPhone |
| Dec 13–16 | Phase 6 for the iPhone: the Exact app under `com.acme.coconuts` on TestFlight, tried on two phones, then the Swift iPhone app stops shipping |
| Dec 17–31 | Phase 5, the Mac, then its part of phase 6: the Swift Mac app stops shipping |

The tabs (the owner, 2026-12-01): the Exact app first kept the four tabs of the Swift app, Finance, Product, Support and Chat
(`HomeTab`, issue #628), and on 2026-12-02 the two starting arrangements Manager and Maker. The owner deleted the tab
layout on 2026-12-04, a tab layout came back as the default the same night, and it was deleted on 2026-12-05. On
2026-12-09 the owner asked for the four tabs back as the default. The native Finance, Product and Support, their blockers
and their detail pages, the Inbox stack, the Search tab, the presets and the choice of agent in Ask stay gone from
`exact/`; the commits that deleted them have the code. A screen for one company is a page that its agent writes
(AGENTS.md, the design rules), not app code. On 2026-12-10 the page tabs became a setting, `tabs` of the layout:
the app code names no tab. On 2026-12-13 the owner decided that the company sets what its people see: the tabs are
layouts of the company, n tabs with Chat as a tab like the others, and a member only chooses among them (The layouts of
a company, above).

From December 14 a new feature of either app is built in `exact/` first, and in Swift only when a release before the
switch needs it. The Exact Build sign-in of the shared Mac expires on December 17: renew it the week before.

| Phase | Swift to port | Exact |
|---|---|---|
| 1 Live data | `APIClient`, `AppStore` (4,102), `Models`, `TunnelConnection`, `Onboarding`, pairing | Done: the pairing, the tunnel, the state and its updates, the model and effort (Model and Effort of the + menu), attachments and the SQLite cache for a launch without the Mac are in `app.ts`, `tunnel.ts` and `crypto.ts` (see Live data). Attachments and the cache need the binary of their grants |
| 2 Chat | `ConversationView` (1,642), `Cards`, `MessagePhotos`, `MessageQueue`, `BotMentions`, `ModelSettingsView`, `LiveView`, `OmniSearch`, previews | Rows done: days, the New line, senders and quotes, photos with their viewer, background processes and Library pages (see Photos), the coconut that waits in photos and the working line, and the queue (see Queue). The blockers of `Cards` were ported and went on 2026-12-10: a question for a person is a GitHub issue (see Inbox). Left: the editing, the holding, the search (removed with the tab layout) and the queue in Not ported, `BotMentions`, `LiveView` |
| 3 Company | `TeamChat` (2,093), `TeamChatView` (1,710), `TeamViews`, `Team`, `PeopleView` | A second family of chats and a notice board, over the same list |
| 4 Business and library | The tabs Finance, Product and Support (`BusinessHomeView`, `BusinessWorkspaceView`, `HomeLaunchView(part: .product)`), `BusinessDashboard` and the other Business files, `Library`, `DocumentPage`, `UsageViews`, `DecisionInboxView`, `AgentProject`, `Bento`, `ChatDeckView`, `SupportDeck` (the rows of Support's open chats and their deck) | Routes and tabs (`select(nav, name)`); Markdown for pages; charts as `svg`. Since 2026-11-30 a page of the Library already renders through the page kit in a web view (see Pages), so Markdown for pages may not be needed |
| 5 Mac | `CoconutMac` (1,599: the window, the sidebar, ⌘K, the inbox), `CoconutApp` (992: the menu bar, Sparkle), `CoconutKit` (2,166: login items, the install, pairing, the service), `CoconutTool` (428), and `ios/Coconut` as the Mac compiles it | `host.macos` in `app.json`; a layout for a wide window with the sidebar of the Swift app; the native parts below. Exact Build builds iOS only, so the Mac app builds on CI |
| 6 Release | Bundle ids, signing, TestFlight, Sparkle | Name the app `com.acme.coconuts` so it replaces the Swift app; sign the IPA on CI as `testflight.yml` does (Exact has an EAS and a CI recipe); keys and a channel for updates. The Mac app keeps `com.acme.coconuts.mac` and ships as `mac-release.yml` ships the Swift one |

Native parts:

| Part | The former Swift app | On Exact |
|---|---|---|
| Noise tunnel | `Tunnel`, now `tunnel/` for the Mac (Noise IK and IKpsk2, 25519, ChaChaPoly, SHA-256; frames of `TunnelFrames`), `URLSessionWebSocketTask` to the relay | TypeScript in the data module (`tunnel.ts`, `crypto.ts`): a stream resource for the socket under `net.websocket`, the same frames. If a phone finds it too slow, a Swift `ExactModule` in `modules/apple/` with the same CryptoKit code. The Mac sidecar keeps `Noise.swift` unchanged |
| Push | `PushNotifications.swift`, APNs from the service | `@exact/push` supplies the APNs or FCM token. The phone proves its registration through `@exact/attestation`. The Mac seals each alert and sends it through the relay. |
| Notification service | `CoconutNotificationService`, `PushShared` (207) | Swift in `exact/notification-service/` (copied for iOS builds to `modules/apple/notification-service`), with a copy of the `PushShared` file `NotificationContent.swift`. It runs no Contract or TypeScript. It gets the app's application identifier as its Keychain group from the patch `notification-service-keychain-group.patch`, so it can read the key the app keeps. It gets no App Group |
| Share extensions | `CoconutShare`, `ShareShared`, `CoconutMacShare` | `share_target` in `app.json` derives an Apple share extension (presentation `compose` or `confirmation`); a route such as `/share` reads `searchParam(entry, "text")` and `sharedFiles(entry, "files")`, and the app asks for the agent. `apps/fieldnotes` does it. The extension of the Mac is not checked |
| Mac menu bar | The status item of `mac/Sources` | A `button` with `-exact-menu="status"` is the status item; its `popovertarget` menu is the menu |
| Sparkle | `mac/Sources/CoconutApp/Updater.swift`, the feed in `updates/` | Exact updates the Contract, assets and `app.ts` of an installed Mac app with signed updates (`deploy.store.macos`). A new grant or native code still needs a new binary, so Sparkle or a notarized download stays for those. Exact's recipe `docs/recipes/mac-binary-updates.md` (new at the pin of Nov 25) links Sparkle 2.10.1 through `host.macos.swiftPackages`, with an `Updates` module in `macos/modules/` |
| Login items and the service | `CoconutKit` (`LoginItems`, `Install`, `PythonLocator`, `Launch`), `CoconutTool` (`coconuts service`, `coconuts install-source`), the plist of `mac/LaunchAgents` and the bundled source | Not checked. The `coconut` tool can stay Swift, built apart and placed with the plist and the source by `host.macos.resources`; `SMAppService` and the menu of the login items need a Swift module in `macos/modules/` |
| Widgets and the Live Activity | `CoconutWidgets` (the widgets, the New agent control and the one Live Activity of the working agents), fed by the glance that `HomeScreenPublisher.swift` writes (`HomeScreen`) and, after the person leaves the app, by the glance that the Mac sends through the relay (`home_screen.py`) | The `activities` extension of Exact Build for the Live Activity (not tried). The component of the widget of the inbox (`InboxCount`: the count of the issues of the inbox) stays, but `app.json` lists no widget, because its App Group made iOS end the app at each suspension (`0xdead10cc`) |

Decisions the first builds should settle: whether Exact Build takes `deploy.store.ios: "A"`, whether it includes the
notification service and the share extension, and what a build of this app costs in worker time.

Decisions the Mac phase should settle: `app.id` names the Apple bundle on both hosts, while the Mac's defaults, Keychain
items and login items are under `com.acme.coconuts.mac`, so the Mac build needs a variant with `idSuffix` `.mac` or
its own manifest; whether `host.macos.resources` can place the plists where `SMAppService` reads them
(`Contents/Library/LaunchAgents`); and how the Exact Mac app is signed and notarized for Sparkle.
