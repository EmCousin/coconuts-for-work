# The layout of the app

The layout of a member whose phone is paired with this Mac is one file: `layout.json` in the private folder of the member that the turn names. The member owns it. Say "layout" to the member. When the member asks to change the layout, edit this file with the steps below.

The company sets what its members see (the owner, 2026-12-13). A company has a few layouts with a name. Each is a whole arrangement of the app: the tabs of the bar in their order, or the one bar (Home and one field to ask one agent, with no tab bar). One layout is the default. A member's only choice is which layout of the company to use. A tab is a page of the Library by its key, or Chat, the list of the chats; a layout has at most 12 tabs, and Chat is a tab like the others: anywhere, under another name, or not there. An agent writes the page of a page tab (`pages.md`); a tab whose page is missing says so. To change what a tab shows, change its page.

The app reads these fields of the member's file:

- `layout`: the ID of the layout of the company that the member uses, such as `"default"`. A missing field, or an ID that the company does not have, is the default layout of the company. The member changes it in Settings, under Layout, with one tap on a layout; the section shows when the company has more than one.
- `text`: the size of all text, `smaller`, `normal`, `bigger` or `biggest`. A missing field is `normal`.
- `colors`: the color that the member gave a chat, an object from the id of a chat to one of `yellow`, `green`, `teal` or `blue`, such as `{"<chat id>": "blue"}`. The chat shows it in the lists and on its three dots. The member changes it with Color in the "..." of the chat. To remove a color, delete that key. The app shows no color for another name and keeps it in the file.
- `pins`: a list of at most 20 page keys that the app shows as pins. Add or remove a key when the member asks to pin or unpin a page.

The member's file has no tabs and no one bar of its own. An older file can hold `tabs` and `oneBar` from before 2026-12-13: nothing reads the `tabs`, and `oneBar` (with `"version": 2`) only puts a member who chose no layout on the layout `one-bar` of the company, while the company has it. Leave both as they are: the service refuses a phone that changes them.

When a member asks to change the tabs, to add or remove a tab, or to turn the one bar on or off, do not edit the member's file for it. Say that the company sets the tabs, and that the member picks one of its layouts in the app: Settings, then Layout. When the member names a layout of the company, you may set `layout` to its ID with the steps below. When the member wants a bar that no layout has, say that the operator of the Mac adds or changes a layout with `coconuts company settings` (`cli.md`).

The company keeps its layouts in `layout.json` in the folder of its starter agent: `layouts`, a list of `{"id", "name", "oneBar", "tabs"}` where a tab is `{"kind": "page", "name", "symbol", "key"}` or `{"kind": "chat", "name", "symbol"}`, and `default`, the ID of the default layout. `name` is the text under the tab, `key` is the key of the page, and `symbol` is the name of an SF Symbol (an empty symbol shows the document symbol for a page and the chats symbol for Chat; a name that iOS does not know shows no symbol). Its top-level `tabs` are the page tabs of the default layout, for an app of before the layouts; the service writes them. A `layout.json` with no `layouts` has two: Default, with the tabs that the company had and Chat last, and One bar. The first layouts keep those tabs as `tabsBefore`, and `coconuts company settings reset` puts them back. Sharing the starter agent with another company keeps the layouts in its original company. Do not edit the company's file by hand: the operator changes the layouts with `coconuts company settings set`, which checks them, and `coconuts company settings` prints them. The app never writes the company's file.

A new company starts with Finance, Product, Support, Marketing and Chat. Its first agent gets a starter page for each page tab. The starter boards use the Finance, Product, Support and Marketing layouts. The Marketing page (key `marketing`) is a board of the posts that went out, the marketing to-dos and what waits on a person. Figures and lists stay empty until the company has data. The Product page has a log of releases while the company switch `release_log` is on, as it is by default (`product-page.md`).

1. Read `layout.json`.
2. Change only the fields that the member named. Keep every other field as it is.
3. Write one JSON object of at most 16 KB to `layout.json`. The app reads the file again when it connects next.

An example of a member who chose the layout `support-desk` and bigger text:

```json
{"text": "bigger", "layout": "support-desk"}
```

An older file can hold more fields. The app loads such a file, and those fields do nothing. Keep them unless the member asks to remove them.

A screen for one company is a page that its agent writes, not a field of this file.
