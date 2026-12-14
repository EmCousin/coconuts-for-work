# Install and update Coconuts on an iPhone

The iPhone app is the Exact app in `exact/`. `docs/exact.md` tells how to build it, run it on a phone with a cable,
and release it. Agent execution and durable storage remain on the configured Mac.

## TestFlight

`.github/workflows/exact-testflight.yml` uploads the app to TestFlight. TestFlight updates the app when the iPhone is
away from the development Mac. Each uploaded build remains available for 90 days.
That workflow reaches only the private group. To give a build to the public TestFlight link, run the `public-testflight`
action of `.github/workflows/app-store.yml` after it; the action adds the newest build that App Review takes and sends it to review.
See [Apple’s TestFlight instructions](https://testflight.apple.com/).

The app is signed by the Apple team of the company and has its bundle ID (`apple_team_id` and `bundle_ids.phone` of the [company file](company.md)): for the example company, `A1B2C3D4E5` and `com.acme.coconuts`.
Its name on the App Store and in TestFlight is **Coconuts for Work**. Until 2026-12-10 it was Coconut Work, because Apple refuses plain Coconut, the name of another developer's app.
TestFlight and the App Store show that name. The installed app displays **Coconuts**.
The private group of the app in App Store Connect has automatic distribution enabled.

Keep this group limited to Gianfranco. Do not add other testers to it.
See [Apple’s internal tester instructions](https://developer.apple.com/help/app-store-connect/test-a-beta-version/add-internal-testers).

Install TestFlight on the iPhone, accept the invitation, and enable automatic updates for Coconuts.
After the install, pair the phone with the Mac. See [Pair the iPhone](install-and-update.md#pair-the-iphone).
An app update does not update the backend. `coconuts update` on the Mac updates the backend.

## Notifications

Release builds register production APNs tokens. Development builds register sandbox tokens.
Coconuts' shared relay holds the Apple push keys. Each Mac encrypts previews before sending them to the relay.
Users do not need their own Apple Developer account or push key.
Open an updated app once to register its token.
