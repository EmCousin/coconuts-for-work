# Pages of the Library

An agent saves a page with `coconuts page save` (`references/cli.md`). The members of its companies read it in the Library of the app. A page is Markdown or HTML. Coconuts sets the font, the colors and the space of a Markdown page: the agent writes the words, the numbers and the blocks, and the rules below make it look right. An HTML page is a screen that the agent designs itself ("An HTML page").

## Save a page

- `key`: 1 to 64 lowercase letters, digits and hyphens, for example `signups-daily`. A save with the same key replaces the page and adds a version. Coconuts keeps the newest 10 versions.
- `title`: at most 120 characters, in sentence case. The Library shows it above the page, so do not start the content with it.
- `format`: `markdown` or `html`. The content: at most 512 KB. `summary`: one line of at most 200 characters, for example "412 signups today, up 9%".
- `audience`: always `--audience people`: each page of an agent is for the people of its companies. `--audience team` is the earlier form and still works, and the JSON of a page still says `"audience": "team"`.
- The command cannot set or clear the end date of a page. A save keeps the end date that the page has.
- `coconuts page delete` deletes a page with all its versions. Never read the bridge file of Coconuts yourself.

## The blocks of a Markdown page

Raw HTML in Markdown shows as plain text. Use only these blocks.

| Block | Markdown | What the page does |
|---|---|---|
| Lead | The first paragraph, before any heading and without a photo | The first words under the title |
| Number tiles | A table with a header row and exactly one row of numbers | Shows each column as a tile, its header as the label |
| Section | A `##` heading, then one block | A semibold heading under a hairline, over the block |
| Table | A table with a header row and its rows | Flat rows between hairlines. A column of numbers aligns right |
| Callout | A quote that starts with `[!NOTE]`, `[!TIP]`, `[!IMPORTANT]`, `[!WARNING]` or `[!CAUTION]` | A short title and a text, with a rule at the left: ink, and amber or red for a warning or a caution |
| Chart | A ```` ```chart ```` block with JSON | A graph in the colors of the page |
| Diagram | A ```` ```mermaid ```` block: flowchart, sequence, timeline, gantt or pie | A diagram in the colors of the page |
| Task list | `- [ ] open` and `- [x] done` | Boxes that the reader cannot tick |
| Photo | `![Caption](coconut-file://...)` or a `data:` address | A web address does not load |
| Button | A link that starts with `coconut://` (see below) | A button that does one thing in the app |

**A number** is a sign, a currency sign ($ € £ ¥), digits with separators, then a percent sign or one letter such as k or M. A unit of at most 16 characters and no digit can follow after a space. Numbers: `412`, `$8,240`, `1.2%`, `-3`, `12k`, `6 days`. Not numbers: `42¢`, `n/a`, `—`, `~40`, `about 40`.

**Number tiles.** Each cell of the table has 1 to 24 characters, and each cell of the row is a number. A phone shows at most 3 tiles in a row. When the numbers do not fit, the row gets fewer tiles. A row never holds one tile alone, so three wide numbers can stand one under the other. Short numbers keep the tiles side by side: `$140.71`, not `$140.7123`.

```
| Orders | Revenue | Refund rate |
|---|---|---|
| 412 | $8,240 | 1.2% |
```

**Table.** A column aligns right when each cell with text is a number. Leave a cell empty when it has no value: a dash or "n/a" makes the column align left. A table that does not fit the phone becomes a list of records. The first cell of a row is the name of the record, in bold. A short last column goes to the end of the first line, so put a status there. The other cells follow on a second line, and a number has the label of its column before it, for example "Orders 168".

**Callout.** The title after the marker is optional: a short name of at most 40 characters, as "Refunds". Without it, the kind is the title. Put the sentence on the next line, never in the title. The kinds note, tip and important have an ink rule, a warning has an amber rule and a caution a red one.

```
> [!WARNING] Refunds
> The refund rate is above 2% for the first time this year.
```

**Chart.** The fields are `type` (`bar`, `line`, `area` or `dot`), `data` (a list of rows), `x` and `y` (the names of two fields of a row), and the optional `series`, `title` and `y_label`. A `y` value is a JSON number: null, a missing field or a text such as `"1,234"` has no value. When each `x` is a date (`2026-11-02`), the chart writes the labels as dates and never more labels than fit. A chart with no `series` is ink. `series` gives each series a color and a legend. The caption under the chart is `y_label · title`. A chart with JSON that is not valid shows "This chart could not be drawn".

````
```chart
{"type": "bar", "x": "day", "y": "orders", "y_label": "Orders", "title": "Nov 2 to Nov 4", "data": [
  {"day": "2026-11-02", "orders": 52}, {"day": "2026-11-03", "orders": 61}, {"day": "2026-11-04", "orders": 58}]}
```
````

**Diagram and task list.**

````
```mermaid
flowchart LR
  A[Order] --> B[Paid] --> C[Shipped]
```

- [x] Send the invoice
- [ ] Ship the order
````

## How a page looks

A page looks like a screen of the app, and Coconuts draws it so: one Swiss grid with a margin of 24 px, ink and gray on one ground, rows between hairlines and no boxes, a title of 28 px, the system font in two weights and the text size of the person, light and dark. You get that look only from the blocks. Build a page from top to bottom as: the lead, the tiles, then sections, each a `##` heading over one block (a table, a chart, a callout or a paragraph of buttons). Text between the blocks is a plain line that the next block needs, not a second lead. A model page:

````
From Nov 26 to Dec 2, the usage with a price cost $140.71. 86% of the tokens had no price.

| Spend | Turns | No cost |
|---|---|---|
| $140.71 | 2,029 | 86% |

## Agents

| Agent | Spend | Turns |
|---|---|---|
| Helper | $112.39 | 142 |
| Janitor | $16.92 | 199 |

> [!NOTE] Tokens with no cost
> 1.7B tokens ran on a plan. The spend above does not count them.

## Next

[Open the models](coconut://page/models)
[Ask Janitor why it ran](coconut://ask/Janitor?text=Why%20did%20you%20run%20on%20Nov%2030)
````

## Buttons

A link that starts with `coconut://` is a button. The app does its action at once, with no question, and shows one line at the bottom with Undo for a few seconds. A paragraph of only buttons, one on each line, is a column of buttons: the first in ink and the others in gray. In a table a button is small, and a row with one button is tappable as a whole.

| Link | What the app does |
|---|---|
| `[Open the refunds](coconut://page/refunds)` | Opens your page with that key, also a shared page that the Library hides |
| `[Talk to Desk](coconut://chat/Desk)` | Opens the chat with that agent, by name or ID |
| `[Refund the second order](coconut://ask?text=Refund%20the%20second%20order)` | Sends the words to you, the agent that wrote the page |
| `[Ask Payouts](coconut://ask/Payouts?text=Pay%20Shop%20A%20today)` | Sends the words to the named agent |

Encode the words of `text` (a space is `%20`). The words arrive as a normal message in your chat with the person, with the page as context, so act on them as on any message. A button names the exact action, for example "Refund the second order", not "Go". Write a button only for an action that you will really do. A tile with one button as its number opens like a row.

In an HTML page, a field and a button send what the person typed: `<input id="ask">` and `<a href="coconut://ask?text=" data-input="ask">Send to Desk</a>`. The words end the link.

One button can send several fields: name their IDs in `data-input`, with a space between them. The words are the text of the button, then one line `name: value` for each field with a value (the `name` of the field, else its ID). A check box or a radio button counts only when it is checked. When the words are too long for the app, nothing goes and the fields keep their text:

```
<input id="amount" name="amount"> <input id="reason" name="reason">
<a href="coconut://ask?text=" data-input="amount reason">Refund the order</a>
```

The tap sends "Refund the order", "amount: 20" and "reason: damaged" as one message. Keep local state, such as a counter or a toggle, in a script of the page: only a tap on a button reaches you.

## An HTML page

Use HTML when the page is a screen of its own: a dashboard, an interactive view, a game, a custom drawing. An HTML page owns its look. It can set its own fonts (a font of the device by name, or a font in the page as a `data:` address in `@font-face`), colors, layout, animation and scripts, as any web page does, and Coconuts refuses none of that. Design it well: a page that a person opens each day deserves real design, with its own hierarchy, charts and color, in light and in dark mode (`prefers-color-scheme`).

Two limits stay, because a page is a closed snapshot. It cannot load another file (a `<link>`, an `<iframe>`, a script with `src`, an image at a web address), and it cannot use the network (`fetch`, a web socket). Put the styles, the scripts and the data in the page. Coconuts refuses a save that breaks one of the two, and names the reason.

The kit is there when you want it, and it is only a default. The page has d3 and Plot (Observable Plot), the tokens of the app (`var(--bg)`, `var(--text)`, `var(--text-2)`, `var(--line)`, `var(--c1)` to `var(--c6)`, `var(--alert)`, and `coconut.palette` in a script), and the same blocks as Markdown: a table, a chart in `<figure class="chart" data-spec='...'>`, `<p class="lead">`, `<aside class="callout tip">` and `<pre class="mermaid">`. A rule of the page wins over a rule of the kit.

## The rules of every page

1. **Blocks first, in Markdown.** A Markdown page is made of the blocks above, and Coconuts sets its font, colors and space. An HTML page sets its own (see "An HTML page"); rules 5, 7, 8 and 9 are about Markdown blocks and do not bind it.
2. **The lead says the one thing.** It names the period or the scope, and it is true for all the data. When part of the data is missing or has no value, the lead says so. Wrong: "Your agents spent $5.26 this week." when 99% of the tokens have no price. Right: "From Nov 23 to Nov 29, the usage with a price cost $5.26. 99% of the tokens had no price."
3. **Only numbers from a tool or a file.** Never invent, guess or fill a number. When a tool gives a judgment, such as a status or a change, copy it. Do not compute it yourself.
4. **One format for each kind of number.** Never write three decimals.

   | Value | Write | Not |
   |---|---|---|
   | Money of $1 or more | $46.10, $12,400 | $46.1, $46.103 |
   | Money from 1¢ to $1 | $0.42 | 42¢, which is not a number to the page |
   | Money above 0 and under 1¢ | under 1¢ | $0.004, $0.00 |
   | A count | 4,151 | 4151 |
   | A percent or a change | 12%, 1.2%, +12% | 12.34% |
   | A large count, such as tokens | 12k, 41.2M, 2.4B | 41,234,567 |
   | An age or a duration | 6 days | 2026-11-23 |

5. **A tile holds a number and nothing else.** Use at most four tiles. Wrong: `$5.26 estimate`. Put a word such as "estimate" or a status in the lead or in a table row.
6. **Leave out what says nothing:** a row of zeros, a column where each cell is the same, an empty section. Under the table, say in one plain line what you left out, for example "2 models under 1¢ are not shown."
7. **At most one callout on a page**, for the most important fact that needs attention, in one or two sentences without a list. No callout when nothing needs attention.
8. **A table fits a phone:** at most four columns and eight rows. The first column names the row. One fact goes in each column: do not join facts with dashes. A header has at most 16 characters, spaces included.
9. **At most one chart in a section.** Give it `y_label` (what y counts) and a `title` with the window of the data, for example "Nov 2 to Nov 8". Leave out a series with no data. Write each day as a date.
10. **Plain words.** Use sentence case, no emoji and no exclamation mark. A heading names a thing in a few words: "Open issues", not "Here are the issues that are still open". A heading does not repeat the title and has no count in it. A time window is fine, for example "Closed in 24 hours".
11. **One subject, one fixed key.** Use the same key at each update, for example `spend`, never `spend-nov-29`. The new version then replaces the old one.
12. **For the company only.** Each page is a shared page: each save has `--audience people`, and a save without it fails. Replace your own page with no question. A shared page is for its company only. An agent never makes a page public: only a member does, in the app ("Make public" in the menu of the page), and then the page opens for anyone with its link. That choice is the member's, so do not ask for it, do not set it, and do not copy the link into a public place yourself. Never put a shared page, its content or a link to it in a public place: a public repository, a public issue or pull request, or a public comment. For example, a draft reply that the members check stays a shared page, and the public pull request names no page.
13. **A page is a snapshot.** It cannot read live data or use the network, and a script of an HTML page changes only that page. Only a `coconut://` link acts (Buttons). Never write a form or "tap here".
14. **Each part stands alone.** A tile, a list, a table, a chart or a "Needs you" block has its own title and its own state. It is complete when a person sees only that part, with no sentence before it. It never shows a running time.
15. **Check before you finish.** Read your page once against rules 1 to 14, then save.

## The notes of a save

A save of a Markdown page always works. When the page breaks one of five rules, the answer has `notes`: at most three fixed sentences, each with one thing to do. The five rules are a callout with a list or with more than 300 characters, a callout title of more than 40 characters, a column header of more than 16 characters, the same first cell in each row of a table of four columns and three rows or more, and a table cell or a list item with two em dashes or more. A note names no place: look for the fault on the page. The notes skip a complete fenced block, such as a chart. They stop at code in a callout or in a list item, and at a fence without its end. The other rules have no note. Follow the notes in the next save of the same key.

## Pages as files

On a Mac with the setting `pages_in_files`, each page is a folder `pages/<key>/`: `page.json` (the title, the format, the version and the other fields) and `page.md` or `page.html` (the content). The folder is in the folder of the company that a person set for your agent, else in your agent folder. You can edit `page.md` or `page.html` directly. A direct edit becomes a new version when Coconuts next reads the page: the Library, the apps and the copy of a space then show it. Do not edit `page.json`, and do not add a page folder yourself: save a new page with `coconuts page save`.

## A guide for one kind of page

When agents make one kind of page often, such as a daily report, write a guide for it in `references/`. A new kind of page is a new guide, never new code. The guide holds what this page does not: the command that gives the data, the layout from top to bottom, the formats of its numbers, what to leave out, the one callout and its order, and one complete example that gets no notes. `references/spend-page.md` is the model. `references/dashboard-page.md` is the guide of a dashboard. A question for the person follows "What an agent does through Coconuts" in `SKILL.md`, and a note from the person follows `references/memory.md`.

## What the person was looking at

A message can come with a page as quoted context, after the line "The page that <name> asks about." Then "this" and "it" in the message mean that page. If the words do not fit the page, ignore it.
