# Coconuts for Work

Coconuts is the app to run your business on GitHub, in a natural way, with an agent built in. Next comes a GitHub alternative for businesses: code, accounting and support. It is not a consumer tool. This is the direction: [VISION.md](VISION.md).

Today it is an app for iPhone and Mac where the members of a business work with its AI agents. The agents run on your own Mac, and the work is in GitHub. When an agent needs a decision from you, it opens a GitHub issue for you, and you answer with a comment or a tick in its body.

Most apps ask you to work for them: you open them, learn them, and keep them tidy. Coconuts is built the other way. The agents do the work, and you see only what needs you.

## What is in it

- **Inbox.** The GitHub issues that wait for you, one each, as GitHub has them.
- **Chats.** Chats with your agents and with the members of your company.
- **Pages.** What an agent keeps for the business: the Finance, Product, Support and Marketing tabs, a report, this month's spending. You ask for a page, and you change it the same way.
- **Agents.** An agent is built in: mote. Each agent is a folder of plain files on your Mac: its instructions, memory, skills and calendar. You can run it with Claude Code or Codex instead.

## Install

On Omarchy or another Arch-based desktop, see [Coconuts on Linux](docs/linux.md).

For the Apple apps, you need a Mac with macOS 15 or later and an iPhone with iOS 18 or later.

1. Run the install command of your company in Terminal on your Mac. It installs Coconut.app and starts Coconuts:

```bash
curl -fsSL https://coconuts-updates.acme.example/install | bash
```

   This repository names no company: each host and id in it is the one of the example company "Acme" (`company.example.json`), which does not exist. The values of a real deployment are in its company file, and its guides and its site name them: a Mac with Coconuts has this page with the command of its own deployment, and the site of a deployment answers at `/install`. See [the company of a deployment](docs/company.md), also to use the standard app with your own Macs or to publish your own.

2. Open Coconuts in the Applications folder. Its window sets up your company, with your agent.
3. [Install the iPhone app](https://testflight.apple.com/join/Example0). The window shows a code for it. Then point the camera of the iPhone at the pairing code in the window. An agent pairs a phone in a terminal: see [Pair the iPhone](docs/install-and-update.md#pair-the-iphone).
4. In the same window, press **Start** at "Finish the set-up with Claude Code". [Claude Code](https://code.claude.com/docs/en/setup) opens in Terminal and does the rest: the skills of your agent, its model, and GitHub. It asks you two questions. Without Claude Code, see [Finish the set-up](docs/install-and-update.md#finish-the-set-up-the-skills-the-model-and-github).

Your iPhone reaches the Mac through an encrypted relay, so the Mac needs no VPN and no open port. To update, run `coconuts update`. More in [install and update](docs/install-and-update.md).

## Where it stands

Coconuts is early. The Inbox and the chats work today, on iPhone and on Mac. Pages work, and much of the rest is being built in the open.

## Development

Work directly on `main`. Check each change by hand, then push: the repository has no automated tests. Read [VISION.md](VISION.md) and [AGENTS.md](AGENTS.md) first: the direction, which only the owner changes, and the design rules. See [architecture](docs/architecture.md), [relay transport](docs/relay-transport.md), [docs/exact.md](docs/exact.md) and [mac/README.md](mac/README.md).

## Removal

See [Remove Coconuts](docs/install-and-update.md#remove-coconuts).

## License

[MIT](LICENSE.md).
