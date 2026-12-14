#!/bin/sh
# Runs `bun exact.mjs <arguments>` in exact/ with the app of your company in place of the example company of app.json
# (docs/company.md): the bundle id and the public key of the updates. Exact reads both only from app.json, so
# scripts/company.py changes app.json for the build and puts it back after it, also after a failure. It does the same
# with google-services.json, the Android Firebase file: the one of your company is next to your company file.
#
#   COCONUT_EXACT_VARIANT=phone   the id of the iPhone app of the App Store (bundle_ids.phone). Without it, the id of
#                                 the Exact Mac app, a cable build and the Android app (bundle_ids.exact).
#   COCONUT_EXACT_BUNDLE_ID=<id>  a bundle id of your own Apple team in place of that id, for a build of your own phone
#                                 (docs/exact.md, "Build for your own phone").
set -eu
here=$(cd "$(dirname "$0")" && pwd)
cd "$here/../exact"
exec python3 "$here/company.py" exact -- bun exact.mjs "$@"
