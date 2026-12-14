# The Spend page

The Spend page shows the members what the agents of this Mac cost: the total, each agent, each model and each day. The command `coconuts spend` reads the usage and does the sums; this guide says what a Spend page shows. Any agent can also use the command for another purpose, for example to answer a question in a chat. Each member of a company of the Mac may see the spend. The page is an ordinary page of the Library. Make it when the person asks for it, or from a routine each morning.

## The recipe

1. Run `coconuts spend [--days N]`. It prints the answer as JSON. `N` is 1 to 42, and 7 unless the person asks for another period. In a run under `coconuts confine`, the command does not work, because the run cannot read the bridge file of Coconuts. There, answer a question of a member about the spend from the page.
2. Write the content to a file, and save one page: `coconuts page save --home <your agent folder> --key spend --title Spend --audience people --file <file>`. The same key replaces the page at each run. The page is shared with each company that shares the agent.
3. For each morning, write the routine file `calendar/spend-page.md` (`references/routines.md`) with `when: 0 7 * * *` and the prompt "Update the Spend page. Follow references/spend-page.md of the coconut skill."

The answer of the command: `start` and `end` (the dates of the period), `total` (`cost_usd`, `before_usd`, `change`, `turns`, `cost`, `tokens`, `no_cost_tokens`, `no_cost_share`), `agents` (`agent`, `cost_usd`, `before_usd`, `change`, `turns`, `turn_cost_usd`, `cost`, `tokens`, `no_cost_tokens`), `models` (`model`, `cost_usd`, `tokens`, `no_cost_tokens`, `cost`), `daily` (`day`, `agent`, `cost_usd`), `harnesses` (`harness`, `cost_usd`, `turns`, `turn_cost_usd`, `tokens`, `turn_tokens`; a harness with recorded turns also has `no_cost_turns`, `turn_seconds` and its tokens by kind: `input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_write_tokens`), `starters` (`starter`, `name`, `cost_usd`, `turns`, `tokens`, `no_cost_turns`: the member ID of the person who started the turns, `system` for routines, small model calls and runs that `coconuts usage record` records, `''` when unknown; `name` is the name of that member in a company of this Mac, else null; `cost_usd` is null when no turn of it has a price) and `price_file`. Each agent and model has `small`: true when it is under 1¢ and under 1% of the tokens. Each list is in the order to show. `starters` covers only the turns that Coconuts recorded, so it need not add up to `total`.

A `cost` is `exact`, `estimate` (from list prices), `plan`, `partial` or `unknown`. `plan` is usage included in a plan, such as a sign-in subscription: it has no cost for each turn. A partial cost is only the known part: some tokens are on a plan or have no price. A plan or an unknown cost has `cost_usd` and `before_usd` null: never write $0.00 for it. `daily` has no rows for it. `change` is a percent against the period before. It is null when a period has tokens with no cost.

## The layout, from top to bottom

1. The lead. With a total `cost` of `exact` or `estimate`: "Your agents spent $46.10 from Nov 23 to Nov 29, up 12% from the week before." Leave out the change when it is null. Write "an estimated" before an estimate. With `partial`: "From Nov 23 to Nov 29, the usage with a price cost $5.26 (an estimate). 98% of the tokens are not in the spend: they ran on a plan or had no price." Write "(an estimate)" only when an agent or a model in the page has an estimate. With `plan`: "From Nov 23 to Nov 29, your agents ran on a plan with no cost for each turn." With `unknown`: "The cost of your agents from Nov 23 to Nov 29 is unknown."
2. A metrics table: Spend (`cost_usd`), Turns, No cost (`no_cost_share` as a percent), Change. Leave out Spend when the total `cost_usd` is null, No cost when it is 0, and Change when it is null. A tile holds only a number, with no word: a word makes the tiles too wide for a row of three on a phone. Put "estimate" and "partial" in the lead and the rows.
3. `## Spend by day`: a bar chart with `x` `day`, `y` `cost_usd`, `series` `agent`. Put the rows of `daily` in `data`, except the rows of an agent with `small` true or with no cost in the period. Leave out the chart when no row is left.
4. `## Agents`: a table with the columns Agent, Spend, Turns, Per turn. Leave out Per turn when the total `cost` is `partial`, or when each value in it is under 1¢.
5. `## Models`: a table with the columns Model, Spend, Tokens.
6. `## Harnesses`, only when `harnesses` has more than one row: a table with the columns Harness, Spend, Turns, Per turn, Tokens per turn (`turn_tokens`). A harness with `no_cost_turns` has turns without a price: say so in one plain line under the table.
7. `## People`, only when `starters` has more than one row: a table with the columns Person, Spend, Turns. Person is `name`. Write "System" for `system`, "Unknown starter" for `''`, and "Unknown member" for a member with no name. Two rows with one name stay two rows.
8. Do not show a row with `small` true. Under its table, write one plain line with the count: "2 models under 1¢ are not shown."
9. At most one callout, about the most important fact, in this order:
   - `no_cost_share` of 50 or more: name the models with `cost` `plan`, and say that the spend does not include their tokens. Without such a model, name the model with the most `no_cost_tokens`.
   - An unknown or partial cost: name the model. With a `price_file`, its price goes in that file. Without it, that model has no price.
   - An agent with a `change` of 100 or more: name it with both amounts.

## The rules

- Use only these blocks. No HTML, no other heading, no other table.
- Copy each number from the answer of the tool. Never invent, guess or fill a number.
- In a table, write "estimate" or "partial" after the amount, for example `$15.20 estimate`. Write "plan" for a `cost` of `plan`. Leave the cell empty for an unknown cost.
- At most 8 rows in a table. With more, show the first 7 and one row "Other" with the sum of the rest.
- Sentence case for the title, the headings and the headers. No emoji.
- With no turns in the period, save the lead sentence "Your agents had no turns from <start> to <end>." and nothing more.

How to write each number:

| Value | Write |
|---|---|
| $1 or more | $46.10 |
| 1¢ to $1 | $0.42 |
| More than 0, under 1¢ | under 1¢ |
| Change | +12% |
| Turns | 4,151 |
| Tokens | 41.2M |

A tile shows only a number, so a Spend tile under $1 is $0.42.

## Example

A week where most tokens ran on a sign-in plan. This page follows each rule. A save of it gets no notes.

````markdown
From Nov 23 to Nov 29, the usage with a price cost $5.26 (an estimate). 99% of the tokens are not in the spend: they ran on a plan or had no price.

| Spend | Turns | No cost |
|---|---|---|
| $5.26 | 2,376 | 99% |

## Spend by day

```chart
{"type": "bar", "x": "day", "y": "cost_usd", "series": "agent", "y_label": "US dollars", "title": "Nov 23 to Nov 29", "data": [
  {"day": "2026-11-23", "agent": "Coconut", "cost_usd": 0.40}, {"day": "2026-11-23", "agent": "Personal", "cost_usd": 0.20}, {"day": "2026-11-23", "agent": "Shop", "cost_usd": 0.10},
  {"day": "2026-11-24", "agent": "Coconut", "cost_usd": 0.52}, {"day": "2026-11-24", "agent": "Personal", "cost_usd": 0.15}, {"day": "2026-11-24", "agent": "Shop", "cost_usd": 0.14},
  {"day": "2026-11-25", "agent": "Coconut", "cost_usd": 0.38}, {"day": "2026-11-25", "agent": "Personal", "cost_usd": 0.22}, {"day": "2026-11-25", "agent": "Shop", "cost_usd": 0.12},
  {"day": "2026-11-26", "agent": "Coconut", "cost_usd": 0.61}, {"day": "2026-11-26", "agent": "Personal", "cost_usd": 0.18}, {"day": "2026-11-26", "agent": "Shop", "cost_usd": 0.09},
  {"day": "2026-11-27", "agent": "Coconut", "cost_usd": 0.44}, {"day": "2026-11-27", "agent": "Personal", "cost_usd": 0.25}, {"day": "2026-11-27", "agent": "Shop", "cost_usd": 0.15},
  {"day": "2026-11-28", "agent": "Coconut", "cost_usd": 0.35}, {"day": "2026-11-28", "agent": "Personal", "cost_usd": 0.12}, {"day": "2026-11-28", "agent": "Shop", "cost_usd": 0.11},
  {"day": "2026-11-29", "agent": "Coconut", "cost_usd": 0.42}, {"day": "2026-11-29", "agent": "Personal", "cost_usd": 0.18}, {"day": "2026-11-29", "agent": "Shop", "cost_usd": 0.13}]}
```

## Agents

| Agent | Spend | Turns |
|---|---|---|
| Coconuts | $3.12 estimate | 412 |
| Personal | $1.30 | 58 |
| Shop | $0.84 partial | 1,906 |

## Models

| Model | Spend | Tokens |
|---|---|---|
| claude-opus-5-5 | $3.90 estimate | 3.1M |
| claude-sonnet-5-5 | $1.10 estimate | 4.2M |
| gpt-6-astra | $0.26 estimate | 2.1M |
| gpt-6.1-sol | plan | 2.4B |

2 models under 1¢ are not shown.

> [!NOTE] Tokens on a plan
> gpt-6.1-sol ran 2.4B tokens on a plan with no cost for each turn. The spend above does not include them.
````
