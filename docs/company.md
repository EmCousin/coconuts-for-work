# The company of a deployment

Coconuts for Work is for any business. One company builds, signs and hosts a deployment of it: the apps under its
Apple team, and three Cloudflare Workers under its account. The repository names no such company. Each value of a
deployment is in one JSON file, its company file.

There are two kinds of settings, and they are apart:

- **The company file** says who builds and hosts: this page. It is a setting of a build.
- **The settings of a company in the app** say what the people of a company see in the app. They are in the service, not in a
  build.

## The file

`company.schema.json` describes each key. `company.example.json` is the example company "Acme": a fresh clone builds
with it, and the tests run with it.

| Key | What it is |
|---|---|
| `publisher` | The legal name in the Developer ID certificate. |
| `apple_team_id` | The Apple team that signs the apps. |
| `bundle_ids.phone` | The iPhone app of the App Store and TestFlight. |
| `bundle_ids.exact` | The Exact Mac app, a cable build and the Android app. |
| `bundle_ids.mac` | Coconut.app of `mac/`. |
| `cloudflare_account_id` | The account of the Workers. |
| `relay.url`, `relay.worker`, `relay.public_pages_domain` | The relay (`relay/`): its address, the name of its Worker, and the zone of the public pages. |
| `links.host`, `links.zone`, `links.worker` | The invite links (`links/`): the host, its zone, and the name of the Worker. |
| `updates.url`, `updates.worker` | The update feed of Coconut.app (`updates/`). |
| `exact_updates.public_key` | The public half of the key that signs the over-the-air updates of the Exact app. |

A file may have a key at the top that a commit does not know yet: `check` names it and goes on. So the file of a
deployment gets a new key before the commit that reads it merges. A wrong or missing known key fails.

No value is a secret: each one is in a shipped app or in a public address. The keys that sign stay secrets of the
GitHub environments.

## Where a deployment keeps its file

`scripts/company.py` takes the first of these:

1. The file that `COCONUTS_COMPANY` names.
2. `company.json` at the root of the checkout. Git ignores it.
3. `~/.config/coconuts/company.json`, for every checkout and worktree of one Mac.
4. `company.example.json`.

On GitHub, the repository variable `COCONUTS_COMPANY_JSON` holds the content of the file. Each release workflow runs
the step `.github/actions/company` after the checkout: it writes the file from the variable, outside of the checkout, names it in `COCONUTS_COMPANY` and checks it. When
the variable is not set, the run fails there with one line, so no run builds the example company for a store.

```sh
gh variable set COCONUTS_COMPANY_JSON --repo <owner>/<repository> < company.json
python3 scripts/company.py check --release    # says which company, and from which file
```

## How a file of a tool gets the values

Some tools read a value only from a file of their own. The committed file has the values of the example company, and
`FILES` of `scripts/company.py` lists which values each file has. A render changes those values and keeps each other
byte. It fails when a value of the example company is left in what the tool reads.

| File | How to build with your company |
|---|---|
| `exact/app.json`, `exact/app.ts` | `sh scripts/exact-own-id.sh <arguments of bun exact.mjs>`. It changes the files for the command and puts them back. `app.json` has the bundle id and the update key, and `app.ts` has the relay in two constants, because Exact takes only a literal in a grant. `COCONUT_EXACT_VARIANT=phone` builds the iPhone app of the store. |
| `links/wrangler.toml`, `relay/wrangler.toml` | `npm run deploy` in the folder. It writes `wrangler.company.toml` and deploys that file. |
| `updates/wrangler.toml` | The workflow "Mac release" renders and deploys it. |

A plain `bun exact.mjs` builds the example company, which is right for the tests and the web build. Such an app
cannot pair: the relay of the example company does not exist. A plain
`wrangler deploy` reads the example company, which names an account that does not exist, and fails.

A Worker gets its values as variables of its `wrangler.toml` (`env.LINKS_HOST`). A workflow gets `COMPANY_PUBLISHER`,
`COMPANY_APPLE_TEAM_ID` and `COMPANY_DEVELOPER_ID` from the step.

## Prove that a file is right

`scripts/company_proof.py` compares what a company file gives with what an earlier commit built from its own files:
`exact/app.json` byte for byte, each Worker configuration, each page of the links Worker, and the identities that the
workflows pick.

```sh
COCONUTS_COMPANY=<file> python3 scripts/company_proof.py --against <commit>
```

## What does not read the company file yet

`ALLOWED` of `scripts/generic_check.py` lists each file that still has a value of one deployment, and the lists only
get shorter. Until a file leaves its list, a second company changes that file by hand.
