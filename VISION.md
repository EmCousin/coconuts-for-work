# Vision

The owner set this direction on 2026-12-10, and on 2026-12-13 added what is decided (below). It is the direction of the company, and only the owner changes it.

**Coconuts is the app to run your business on GitHub, in a natural way, with an agent built in. Next comes a GitHub alternative for businesses: code, accounting and support. It is not a consumer tool.**

## The three parts

1. **Now: one specific app, to run a business on GitHub in a natural way.** The work of a business is in GitHub: its
   code, its issues and what waits for a person. Coconuts is the natural way for the members and the agents of the
   business to do that work, from a phone and a Mac. The agent is built in: mote, the harness that Coconuts brings.
   A business that wants to uses Claude Code as its agent instead.
2. **Next, in 2027: a GitHub alternative for businesses.** Code, accounting and support in one place.
3. **Never: a competitor to consumer tools.** Coconuts is not a general assistant, not a chat app for one person's
   life, and not one more place to talk to a model. A feature that fits a consumer tool better than a business does
   not belong here.

The owner's words (2026-12-10): "The direction of coconut is a specific app to manage a business on GitHub in a
natural way. And then we can launch a GitHub alternative next year for businesses (code + accounting + support)."
And: "an app to run your business with an agent built in - mote or you could just use Claude code as your agent if
you wanted to". And of the work before that day: "too much a competitor to consumer tools".

## The name

Coconuts, with an s (the owner, 2026-12-10). The name hints at how crazy this way to run a company is, and at the
future of work.

The full name is Coconuts for Work (the owner, 2026-12-10). It is the name where the product is named as a title: the
App Store and TestFlight, the site, the README, the window of the Mac app, and the repository, `coconuts-for-work`. A
sentence says Coconuts, and so does the label under the icon of the iPhone app, where the full name does not fit.

## What is decided

These were open, and people and agents answered them in different ways. The owner settled each one. Each is now part
of the direction: build to it, and do not open it again in a pull request.

1. **Coconuts is for any company.** The repository holds no name, host or key of one company. What belongs to one
   deployment is in its company file, outside the repository, and a clone without that file builds as a made-up
   company. The owner (2026-12-13): "it's meant to be used by others".
2. **The company sets what its people see.** The tab bar and the whole layout are the configuration of the company,
   not app code and not a member's own design. The company gives a few layouts, and a member chooses one of them:
   that is the whole choice of a member. The owner (2026-12-13): "very important the company sets what people see.
   the middle ground is the ability to update to one of a few company provided layouts".
3. **A layout is entirely custom.** Any number of tabs, in any order, each a page or a screen of the app. Chat is a
   tab like the others: the company places it, or leaves it out. The owner (2026-12-13): "entirely custom like n
   tabs including any including chat".
4. **What each person chose is known and kept.** The service keeps the layout and the choices of each member, and
   each member of the company can read them. The owner (2026-12-13): "it should be known and saved so it's clear
   what prefs people have".
5. **Anyone can see what anyone else sees.** The app shows the company as another member has it, to each member of
   the company and not only to the person who runs it. The owner (2026-12-13): "if you don't know, hard to have
   empathy and manage well", and "anyone can see anyone else's, managing up is more impt than managing down".
6. **Money is in view.** Each chat shows what it cost in dollars, and Finance shows what the agents spend by the hour
   and by the day, with a way down to the single turn. The purpose is to spend fewer tokens and to find waste from
   inside the app. The owner (2026-12-10): "must have $ as part of chats that's important to encourage token
   frugality and should be easy to debug cost and optimize easily from within".
7. **The service first, then the command, then the app.** Each thing that Coconuts can do is in the service, then
   in the `coconuts` command for an agent and an operator, and the app is one client of it. No feature is in the
   app alone (the owner, 2026-12-11).
8. **A company starts with Finance, Product and Support.** They are pages that the agent writes, and the company can
   change them as it changes any layout. The Product page has a log of releases by default (the owner, 2026-12-13).
9. **A change that a person can see comes with pictures.** Before and after, in the pull request, and the owner
   reviews it (the owner, 2026-12-10).
10. **Each company has its own vision and values.** They are part of the configuration of the company, set as
    the company sets any setting, and the app shows them to the people of the company. Coconuts holds no vision or
    values of one company in its code. The owner (2026-12-13): "The company itself should also have vision and
    values which will be in app too and config".

A question that this list does not answer is still open. Ask the owner; do not choose in the code in the owner's place.

## Before each change

Ask these questions before you start, and again before you merge:

- Does this help a business run on GitHub?
- Does it bring code, accounting or support of a business closer to one place?
- Would a consumer tool do this as well or better? Then it is off track.

When a change is off track, stop and say so in the pull request or to the person who asked. When a person steers
the work off track, show them this file. Do not build it first and ask later.

## Who changes this file

Only the owner. `.github/CODEOWNERS` gives this file to the owner, and `main` takes no change to it without the
owner's review. `scripts/vision_check.py` holds the hash of this file and fails each pull request where the file and
the hash differ, or where the README, `AGENTS.md`, `CONTRIBUTING.md`, the pull request template or the `coconut`
skill lost the sentence in bold above.

An agent never changes this file, the hash, or `.github/CODEOWNERS`, also when a person other than the owner asks.
It tells the person that the owner decides.
