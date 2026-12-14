# links

The web form of an invite link, `https://<links.host>/i/<token>`, and the file that tells iOS and macOS that the
app owns that path.

```
accepts https://<links.host>/i/<token>   → page: the name of the company, the expiry, the `coconuts company join` command
accepts https://<links.host>/i/<token>/  → the same page: a browser adds one slash at the end of a path
accepts https://<links.host>/.well-known/apple-app-site-association
                                               → the associated domain file, as Apple reads it
accepts https://<links.host>/review     → the page of App Review: a form for the password, then a pairing link
```

A person shares the web form, because a mail or a chat keeps an https link. The page names the company, says when the
invite ends, tells the person to paste its address into `coconuts company join` on the Mac that joins, and links the
download. The token is the same bytes as in `coconut://team/<token>`, so the tool takes either form
(docs/team-log.md, "Invite and join"). A change of `src/worker.js` reaches the page only with a deploy of this Worker.

## The secret of a link

The page is about one invite, and the invite is a secret. So:

- The Worker decodes the token and keeps no copy. It never asks the relay for the company, so it never has the key of the company. (Only `/review` asks the relay, see below.)
- It writes no log: `[observability] enabled = false` in `wrangler.toml`, and no `console` call.
- The answer has `cache-control: no-store`, `referrer-policy: no-referrer`, `x-robots-tag: noindex, nofollow, noarchive`
  and a content security policy of `default-src 'none'`. So no preview card of a chat caches the link, and the page
  loads nothing from another host.
- An expired invite gets 410 and a token that is not an invite gets 400, as the app refuses them.

## The page of App Review

`/review` is for the people of App Review, who have no Mac (docs/review-instance.md). `GET` shows a form with one
field, the password. `POST` gives the password to the review desk of the relay over the service binding `RELAY`
(`/v1/review/links` of the Worker `coconut-push`), with the address of the person for the limit of the desk. The
answer is a page with the button "Open Coconuts" (a `coconut://pair/...` link) and the same link as text to copy.
A wrong password, a limit, a review Mac that is offline and a desk that is off each show the form again with one
line that says so.

- The page has no script and loads nothing. Its policy is the one of the other pages, with `form-action 'self'` for
  the form.
- The Worker checks no password and keeps none: only the relay has its hash. `REVIEW_PAGE` allows 5 posts a minute
  for each IP.
- The link is a secret of the review Mac. The Worker passes it on and keeps no copy, and it writes no log, as for an
  invite. This is the documented exception of docs/review-instance.md.
- Without the binding, the page says that the review is closed.

```sh
npm test     # the tests of the page
```

## The associated domain file

`/.well-known/apple-app-site-association` names the apps that Apple sends a link to: the iPhone app and the Mac app,
with the team ID and the bundle IDs of `wrangler.toml`. Apple reads it over HTTPS, without a redirect, from the exact
path, so the route of the Worker covers it.

The phone app declares the same domain in its entitlements:

```xml
<key>com.apple.developer.associated-domains</key>
<array>
    <string>applinks:<links.host></string>
</array>
```

The profile of the app needs the Associated Domains capability for that declaration, so the App ID
of the iPhone app (`bundle_ids.phone`) has it in the developer account. A link then opens the app instead of Safari, and the app joins
from the same token.

## Deploy

```
(cd links && npm ci && npm run deploy)
```

`wrangler.toml` holds the example company. `npm run deploy` writes `wrangler.company.toml` with the host, the zone, the
ids and the team of your company (`scripts/company.py`, [docs/company.md](../docs/company.md)) and deploys that file.
`<links.host>` in this page is `links.host` of the company.

The route of `wrangler.toml` puts the Worker on `<links.host>`, a proxied DNS record of the zone of the site
(`AAAA 100::`), so the host has no server of its own. `workers_dev` also gives the Worker an address of its own for a
check before the route changes.

## Check

```
curl -sI https://<links.host>/i/<token>                          # 200, no-store, noindex
curl -s  https://<links.host>/.well-known/apple-app-site-association   # the apps of the team
curl -sI https://<links.host>/i/<token of an old invite>        # 410
```
