# A dashboard

A dashboard is one screen of the work of a company: number tiles, then one list of what waits. It is a page of the Library that a member can pin.

## Save a dashboard

`dashboard.html`, beside this guide, is the whole page of the plain dashboard. It is one ready template, not the only form: `board-page.md` is a second one, with charts, and an agent can write a dashboard of its own design as an HTML page (`pages.md`, "An HTML page"). The page draws its data from the script `display-state`. A saved page needs only `dashboard.html` and the data. The command below needs `jq`. Its path of `dashboard.html` starts at the folder that holds `skills/`; use the path of the file beside this guide on your Mac. It writes the arguments of the save to `dashboard-save.json`:

```
jq -n --rawfile html skills/coconut/references/dashboard.html '{
  key: "grow", title: "Grow",
  tiles: {"1-gmv": {label: "GMV · 30 days", value: "$38.2M", note: "+4.1% vs the month before"},
          "2-revenue": {label: "Revenue · LTM", value: "$24.6M"}},
  alert: {title: "Risk reviews past SLA", count: 1},
  todos: {"1": {title: "Reconcile the November payout fees", detail: "You · Nov 30", urgent: true}}
} as $data | {key: $data.key, title: $data.title, format: "html",
  content: ($html + "\n<script type=\"application/json\" id=\"display-state\">" + ($data | tojson | gsub("</"; "<\\/")) + "</script>\n")}' > dashboard-save.json
```

Save the page with `coconuts page save` (`references/pages.md`), and give the content on standard input:

```
jq -r .content dashboard-save.json | coconuts page save --home /path/of/your/agent/folder \
  --key "$(jq -r .key dashboard-save.json)" --title "$(jq -r .title dashboard-save.json)" \
  --format html --audience people --file -
```

Each save replaces the page, so send all the data at each change. A save with equal content writes nothing. The page takes the current `dashboard.html` at each save. A new template reaches a dashboard at its next save.

## The data

Each group is an object with one key for each entry. The page shows the entries of a group in the order of their keys, so start a key with its place: `1-gmv`, `2-revenue`. An entry with `to` opens that `coconut://` link at a tap (`pages.md`, Buttons).

| Key | Entry | What the page shows |
|---|---|---|
| `tiles` | `label`, `value`, `note` (optional) | Tiles, two in a row. `value` is one number |
| `alert` | `title`, `count` | One red line, "title: count". Absent while `count` is 0 |
| `waiting` | `title`, `detail` (optional), `waited`, `late` (optional) | A row with how long it waited at its end, red when `late` |
| `needs` | `title`, `agent`, `letter`, `face` (optional) | An issue that waits for a person, with the square of the letter of its agent |
| `todos` | `title`, `detail`, `urgent` (optional) | A row with a ring, red when `urgent` |
| `empty` | `title`, `message` | Shown while the list has no row |

`face` is the gray of the square: 0 light gray (the default), 1 dark gray, 2 mid gray, 3 ink. It has no other effect.

The list shows `alert`, then `waiting`, `needs` and `todos`.

## Rules

1. Rules 2 to 4 and 10 of `pages.md` hold: only numbers from a tool or a file, one format for each kind of number, plain words.
2. A tile holds a number and nothing else. At most six tiles.
3. Leave out a group that the dashboard does not have. Do not send an empty one.
4. Change the dashboard when its data changes.
5. A tile with no value yet shows an empty line, so never send one. Send the last value that exists, and write its day in `note`: "Yesterday: 82". Never invent a value. When no value exists, leave out the tile.
