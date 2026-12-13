# The layout of the app

The layout of a member whose phone is paired with this Mac is one file: `layout.json` in the private folder of the member that the turn names. The member owns it. Say "layout" to the member. When the member asks to change the layout, edit this file with the steps below.

The app opens on a tab bar: up to three page tabs, then Chat. Each page tab shows the page of the Library with its key. An agent writes that page (`pages.md`); a tab whose page is missing says so and offers to remove the tab. To change what a tab shows, change its page. The app reads these fields of the file:

- `tabs`: the page tabs, in order, each `{"name": "...", "symbol": "...", "key": "<page key>"}`. The app shows the first three. `name` is the text under the tab, `key` is the key of the page, and `symbol` is the name of an SF Symbol (an empty or missing symbol shows the document symbol; a name that iOS does not know shows no symbol). An empty list is a choice: only Chat. The field counts only when each entry has a `name` and a `key`: the `tabs` of an older file, with `blocks`, does nothing. The member adds the page that shows with Add to tab bar in its menu, and removes it with Remove from tab bar.
- `oneBar`: true shows the one bar, with no tab bar: Home and one field to ask one agent. False or missing shows the tabs. It counts only with `"version": 2` in the file: write both together. The member changes it with the switch One bar in Settings, and back with Show the tab bar in the plus menu of the bar.
- `text`: the size of all text, `smaller`, `normal`, `bigger` or `biggest`. A missing field is `normal`.
- `colors`: the color that the member gave a chat, an object from the id of a chat to one of `yellow`, `green`, `teal` or `blue`, such as `{"<chat id>": "blue"}`. The chat shows it in the lists and on its three dots. The member changes it with Color in the "..." of the chat. To remove a color, delete that key. The app shows no color for another name and keeps it in the file.
- `pins`: a list of at most 20 page keys that the app shows as pins. Add or remove a key when the member asks to pin or unpin a page.

A new space starts with Finance, Product, Support and Chat. Its first agent gets a starter page for each page tab. The starter boards use the Finance, Product and Support layouts. Figures and lists stay empty until the space has data.

The space keeps its tabs in `layout.json` in the folder of its starter agent. Sharing that agent with another space keeps the layout in its original space. Only its `tabs` count. A member whose own file has no `tabs` field gets the tabs of the space's file. A member's own `tabs` wins, also an empty list. Edit the space's file only when a member asks to change the tabs of the whole space. The app never writes it: Add to tab bar and Remove from tab bar write the member's own file, starting from the space's tabs.

1. Read `layout.json`.
2. Change only the fields that the member named. Keep every other field as it is.
3. Write one JSON object of at most 16 KB to `layout.json`. The app reads the file again when it connects next.

An example with two page tabs:

```json
{"version": 2, "text": "normal", "tabs": [{"name": "Plan", "symbol": "list.bullet", "key": "plan"}, {"name": "Notes", "symbol": "", "key": "notes"}]}
```

An older file can hold more fields. The app loads such a file, and those fields do nothing. Keep them unless the member asks to remove them.

A screen for one space is a page that its agent writes, not a field of this file.
