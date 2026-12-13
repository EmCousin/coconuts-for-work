# A board

A board is a dashboard with more to see: a grid of tiles with charts, a change beside each number, and lists of what waits. Use it for the screen that a member opens most, such as a tab. `dashboard-page.md` is the plain form: number tiles and one list.

## Save a board

`board.html`, beside this guide, is the whole page. It draws its data from the script `display-state`, as the plain dashboard does. The command needs `jq`. Its path of `board.html` starts at the install folder of Coconuts: give the full path of the file on your Mac.

```
jq -n --rawfile html skills/coconut/references/board.html '{
  key: "sales", title: "Sales", accent: "green",
  tiles: [
    {kind: "hero", label: "Sales · 30 days", value: "$38.2K", wash: true, tone: "good",
     delta: {text: "+4.1%", up: true, rise: true, label: "vs the 30 days before"},
     series: [["2026-11-01", 1180], ["2026-11-02", 1320], ["2026-11-03", 1275]], series_name: "This month"},
    {kind: "stat", half: true, label: "Orders", value: "412", note: "Yesterday: 14"},
    {kind: "stat", half: true, label: "Refunds", value: "3", tone: "bad"},
    {kind: "list", label: "Waiting", rows: [{title: "Answer the wholesale request", detail: "2 days", mark: "ring", urgent: true}],
     empty: {title: "Nothing waits", message: "New requests show here."}}
  ]
} as $data | {key: $data.key, title: $data.title, format: "html",
  content: ($html + "\n<script type=\"application/json\" id=\"display-state\">" + ($data | tojson | gsub("<"; "\\u003c")) + "</script>\n")}' > board-save.json
```

Save it with `coconuts page save`, as `dashboard-page.md` shows. Each save replaces the page, so send all the data at each change.

## The data

`accent` is `green`, `blue` or `violet`. `tiles` is a list, in the order of the screen. A tile:

| Field | What it does |
|---|---|
| `kind` | `hero` (full width, a large number), `stat`, or `list` |
| `half`, `wide` | `half`: two such tiles share a row on a phone. `wide`: the tile takes the full width on a wide screen |
| `label`, `aside` | The name of the tile, and a short word at its right |
| `to` | A `coconut://` link that the tile opens at a tap (`pages.md`, Buttons) |
| `value`, `unit` | The number, as text, and a small unit after it |
| `delta` | `{text, up, rise, label}`: the change as a pill. `up` is whether it is good, `rise` is where the arrow points (without it: as `up`) |
| `note`, `note_tone` | One line under the number; `good` or `bad` colors it |
| `tone`, `wash` | `good`, `bad`, `calm`, `alt` or `warm`: the color of the marks of the tile; `wash` lays the tone under the tile |
| `series`, `prev` | `[[day, value], ...]`: a line chart, and the window before it as a dashed line. A chart needs two points or more. `series_name` and `prev_name` name the two lines |
| `unit_of` | The unit of the values of `series` and `bars`: `"$"` (the default) or `""` |
| `bars` | `[{l, v, tone}]`: a bar for each entry; the tone `bad` makes a bar red. `tall` shows the labels, `counts` the value over each bar, `even` draws the past bars as strong as the last |
| `parts` | `[{name, value}]`: one bar split into its parts. Each part has a color of its own, the accent first; with more than five parts the colors repeat |
| `rows` | `[{title, detail, trail, mark, letter, urgent, late}]`: the rows of a list tile. `mark` is `ring` (a thing to do) or `face` (the square of an agent, with its `letter`). A row with `to` opens that link: a `coconut://` link, or an `https://` link, which the app opens in the browser. `most` on the tile is how many rows show before "Show all" (6 without it) |
| `foot` | `[[label, value], ...]`: small figures at the foot of the tile |
| `empty` | `{title, message}`: shown while a list has no row |

## The board of a session

A board can be the display of one session of the agent, when its harness keeps a display for a session and can change it with a patch. Then a script brings the numbers with no call of a model, and the session draws: a member writes "put the open orders first" in a chat, and the agent changes the display.

The display of such a session holds the board and its data:

| Key | Holds | Who writes it |
|---|---|---|
| `html` | The page: `board.html`, or a page that the session wrote itself | The session |
| `key`, `title`, `accent` | The page of the Library that shows the board | Set once |
| `tiles` | `{id: tile}` | The script writes its tiles; the session adds tiles of its own |
| `order` | `[id, ...]`: which tiles show, and where | The session. The script only adds a new id at the end |
| `edits` | `{id: {field: value}}`: what the session changes of a tile of the script. It stays over each refresh. A `null` takes the field away | The session |
| `hide` | `{id: true}` | The session |

`board.html` draws this form too, from the data block of a saved page and from a `state` message of a client that shows the display. Always write `order`: without it the tiles show in the order of their keys.

A diff replaces a list whole, so `tiles` is an object, and a script changes one tile with a patch of that tile. A script never takes back `order`, `edits`, `hide` or `html`.

## Rules

1. The rules of `dashboard-page.md` hold, but for the count of the tiles: a board shows what one screen needs, and a phone shows two `half` tiles in a row.
2. A chart shows only numbers from a tool or a file. Do not fill a day that has no number.
3. A tile that the session adds with a number in it goes stale. Write such a tile only for words or a link, or add the number to the script.
4. Never write `<` into the data block as it is: the command above writes it as `\u003c`.
