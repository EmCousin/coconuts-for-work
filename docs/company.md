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
with it, and the tests run with it. Its hosts end in `.example`, a name that no real host can have, and that is how
each part knows the example company: it builds and runs as a preview, and it installs, signs and deploys nothing.

The file describes two things, and a company fills in one or both.

**A server.** The Coconuts service on the Macs of a company. It has three values, and needs the first two:

| Key | What it is |
|---|---|
| `relay.url` | The relay: where a Mac makes a new company, registers the route of its phones and sends notifications. |
| `relay.public_pages_domain` | The zone of the public pages, which that relay serves. |
| `links.host` | The host of the web form of an invite link. The helper of a service that is built from a clone gets it (`scripts/team.py build`). Without it, that helper makes web links of the example host: share the `coconut://team/…` form. |

**A publisher.** A company that builds its own apps and hosts their services. It fills in each other key too
(`x-publisher` of the schema lists them, and a build or a deploy without one of them fails with one line):

| Key | What it is |
|---|---|
| `publisher`, `apple_team_id` | The legal name in the Developer ID certificate, and the Apple team that signs the apps. |
| `bundle_ids.phone`, `bundle_ids.exact`, `bundle_ids.mac` | The iPhone app of the App Store and TestFlight; the Exact Mac app, a cable build and the Android app; Coconut.app of `mac/`. |
| `mac.label_prefix` | The start of the launchd labels of a Mac: `<prefix>.service` (the login item of the service), `<prefix>.relay`, `<prefix>.tunnel`. |
| `mac.sparkle_public_key` | The public half of the key that signs each archive of the update feed of Coconut.app. |
| `updates.url`, `updates.worker` | The update feed of Coconut.app (`updates/`), which also serves the install script at `/install`. |
| `exact_updates.public_key` | The public half of the key that signs the over-the-air updates of the Exact app. |
| `app_store.app_id`, `app_store.public_testflight_group` | The iPhone app in App Store Connect, and its public TestFlight group. |
| `links.zone`, `links.worker` | The invite links (`links/`): the zone of `links.host`, which is an associated domain of the apps, and the name of the Worker. |
| `relay.worker` | The name of the Worker of the relay (`relay/`). |
| `site.url`, `site.worker`, `site.support_email`, `site.iphone_url` | The public site (`site/`): its address, its Worker, the mail address of the privacy page, and where `/iphone` sends a person for the iPhone app. |
| `cloudflare_account_id` | The account of the Workers. |

One more file belongs to a publisher with an Android app: `google-services.json` of its Firebase project, next to its
company file. `exact/google-services.json` is a stand-in of the example company with no project behind it, and an
Android build of another company without its own file fails with one line.

A file may have a key at the top that a commit does not know yet: `check` names it and goes on. So the file of a
deployment gets a new key before the commit that reads it merges, and a new key is always a new key at the top. A
wrong known key fails.

No value is a secret: each one is in a shipped app or in a public address. The keys that sign stay secrets of the
GitHub environments.

## Use the standard app with your own server

The standard app is the app of a publisher, in the App Store and as Coconut.app. A company uses it as it is and runs
the service on its own Macs: its chats, its pages and its agents are on those Macs. It builds nothing.

- **Install the Coconut.app of the publisher.** Its source package carries the company file of the publisher, so the
  service of the Mac has the relay of the app with no file of your own. This is the path of the README.
- **Or run the service from a clone.** A clone has no company file, so it is the example company and reaches no relay.
  Write `company.json` with the values of a server, which the publisher of the app publishes at `/server.json`
  of its site (`scripts/company_site.py`): `curl -fsSL <site of the publisher>/server.json > company.json`.

What ties a server to the publisher of its app:

- **The relay.** The app of a phone reaches one relay, the one of its publisher: the address is in the binary and in
  its permissions. A pairing code needs the phone and the Mac on that relay, and a pairing link carries the relay of
  the Mac, which the app refuses when it is another one ("This Mac uses another Coconuts server"). So a server pairs
  with the standard app only through the relay of its publisher. The relay sees route ids, timing and sizes, never
  content.
- **Notifications.** The push credentials belong to the publisher of the app, and the phone registers its route on
  the relay of the app. A server sends through that relay, or its phones get no notification.
- **Invite links.** The web form of a link opens the app only on the host of the publisher (`links.host`, an
  associated domain of the app). Coconut.app of the publisher makes links with that host. A link carries the relay of
  its company inside, so the Macs of a company can keep their company log on another relay; their phones still
  reach them through the relay of the app.
- **Updates of Coconut.app.** They come from the feed of the publisher, signed with its key, with its company file.

A relay of your own does not work with the standard app: the phone cannot pair. That needs your own app.

## Fork the app

A company that publishes its own apps fills in the whole file: its Apple team and bundle ids, its relay, links and
updates Workers, its keys, its App Store record and its site. Then:

```sh
python3 scripts/company.py check --release            # the file is complete and is not the example
gh secret set COCONUTS_COMPANY_JSON --repo <owner>/<repository> < company.json
cd relay && npm run deploy                            # and links/: the Workers of the company
python3 scripts/company_site.py deploy                # the site, with /install and /server.json
```

The release workflows build the apps with the file of the secret. Its Macs install with
`curl -fsSL <site.url>/install | bash`, which is `updates.url` + `/install`.

## Where a deployment keeps its file

`scripts/company.py` takes the first of these:

1. The file that `COCONUTS_COMPANY` names.
2. `company.json` at the root of the checkout. Git ignores it.
3. `~/.config/coconuts/company.json`, for every checkout and worktree of one Mac.
4. `company.example.json`.

On GitHub, the repository secret `COCONUTS_COMPANY_JSON` holds the content of the file. Each release workflow runs
the step `.github/actions/company` after the checkout: it writes the file from the secret, outside of the checkout,
names it in `COCONUTS_COMPANY` and checks it. When the secret is not set, the run fails there with one line, so no run
builds the example company for a store.

No value of the file is a key, yet it is a secret and not a variable: GitHub prints what a step is given, and anyone
can read the log of a run of a public repository. The step also hides each value by itself
(`company.py github-masks`), so a later line that names one, such as the publisher in the environment of a step,
shows `***`. A deployment that still holds the file in a variable of the same name keeps working: set the secret, then
delete the variable (`gh variable delete COCONUTS_COMPANY_JSON`). The logs of earlier runs keep what they printed until
they are deleted or expire.

```sh
gh secret set COCONUTS_COMPANY_JSON --repo <owner>/<repository> < company.json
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
| `updates/wrangler.toml`, `updates/install.sh` | The workflow "Mac release" renders the first and deploys it, and `scripts/mac_feed.py` writes the install script of the company into the feed. |
| `site/` | `python3 scripts/company_site.py build` writes the site of the company into `build/site`, and `deploy` deploys it. |
| `tunnel/TeamLog.swift` | It has the host of the invite links. `scripts/mac_app.py` compiles and packages the file of the company, and `scripts/team.py build` compiles it in a checkout. |
| `app-store/listing.json` | `scripts/appstore.py listing` puts the review page of the company (`links.host`) in place of the example's. |
| `README.md`, `docs/`, `skills/` | They name the hosts and the ids of the example company. The source package of an install carries them with the values of its company (`render_text`), so the agent of a Mac reads the install command and the labels of its own deployment. |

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

## Coconut.app and an installed service

`scripts/mac_app.py` builds Coconut.app for the company of the file:

- **Info.plist** has the id of the bundle, the feed and the key of the updates, the relay, the start of the launchd
  labels (`CoconutLabelPrefix`) and the address of the iPhone app. The Swift sources name no company: the app and its
  `coconut` tool read these keys at each start (`mac/Sources/CoconutKit/Company.swift`). The id of the bundle is also
  their preference domain. A binary outside of a bundle (`swift build`) is the example company.
- **The login item** of the service is `<mac.label_prefix>.service`, written at the build.
- **The source package** carries `company.json`, the file of the build. `scripts/deploy.py` installs it at the root of
  the install folder with the rest of the source, and there the service (`backend/coconut/company.py`) and the scripts
  (`scripts/host.py`, `scripts/tunnel.py`) read it. The order is the one above: `COCONUTS_COMPANY`, `company.json` of
  the folder, `~/.config/coconuts/company.json`, then the example.

A Mac that was installed before the company file gets the file with its first update, because the app brings its own
`deploy.py` and package. Until then, and for any install without a file, the service keeps the relay of the route
that its tunnel saved (`<data>/tunnel/route.json`), so its phones and its notifications go on. The relay of a company
that a Mac made or joined is in its database and never comes from the file. The service says at each start which
company file and which relay it has.

## The example company cannot become an install

A clone without a company file builds the example company. It cannot be taken for a deployment or touch one:

- Coconut.app of the example has its own bundle id, preference domain and labels. Outside of `--preview <folder>` it
  prints one line and quits, and it registers no login item.
- `scripts/deploy.py` installs a package of the example company only for a preview, and it refuses a package of one
  company over the install of another (other names of the login items).
- `scripts/host.py install-service` and `scripts/tunnel.py install` write no LaunchAgent for it.
- `updates/install.sh` of the repository stops at its first line of work, `scripts/mac_app.py` signs no build of it,
  and `scripts/mac_feed.py`, `scripts/company_site.py deploy`, `scripts/appstore.py` and each release path refuse it.

## What is left in the repository

`ALLOWED` of `scripts/generic_check.py` holds no value of a deployment any more: only this repository, its code
owner, the publisher of the license and the harness. Two files still belong to one deployment and are not text:
`.github/exact-mac/developer-id.provisionprofile`, which the workflow "Exact Mac" embeds, and `site/qr.svg`, a picture
of the address of `/iphone` of one site.
