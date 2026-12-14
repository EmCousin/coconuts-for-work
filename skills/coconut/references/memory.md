# The memory of a company

The home of the agent of a company is one folder: your agent folder. The memory of the company is plain files in that home, beside its guides and its calendar.

```
<your home>/
  memory/     one file for one topic. You write these files and keep them current.
```

There is no index file and no log file. The file names and the first lines are the index. The git history of the home is the log.

## What is a note

A note is something that the person gives you to keep, not a task: a voice note, a quote, a link for later, a capture, a fact with "note" or "remember". A decision or a preference that the person states in any chat is a note too.

## Save a note

1. In a company with other members, choose the place first (see "One member in a company with other members"): the private part of a note goes to the private folder of the member.
2. Search `memory/` for the topic of each part of the note (see "Find a note"). Update the file of that topic. Make a new file only when no file fits.
3. A thing that the person must do is a file too: `memory/to-do.md`, one line for each thing, with the date.
4. When a part is not clear, ask the person one short question. Do not guess.
5. Tell the person in one or two lines what went where. Always answer: never stay silent after a note.

## How to write a file of `memory/`

- One topic in one file: a person, a plan, a decision, a preference.
- A file holds durable facts. The status of a task in work (what is done, what is next, a running log) does not belong in memory: it belongs to the task, in its GitHub issue, its pull request or its own notes. When the task ends, write the facts that stay true into memory in a few lines.
- The name says what the file is, in small letters with hyphens: `ana-sister.md`, `flight-preferences.md`. A search for the topic must find the name.
- The first line says the main fact or the topic in one sentence. Then it says `(Also known as: …)` with 5 to 10 plain words for the same topic: the thing, what one does with it, the system, a synonym. Put no name of a customer and no mail address in that line. Do not start with a heading. Leave the second line empty. Each new file gets this first line. When you next change an older file, give it this first line too.
- Write in your own words. After each fact, name who said it and the date: `(Gianfranco, 2026-12-04)`.
- When a new note changes an older fact, write the new fact, and keep the old one in one line with its date.
- When a file names the topic of another file, write the name of that file.

## Find a note

Search before you answer a question that the facts, people, plans, preferences or earlier decisions of the person can change. Do not search for a question that they cannot change, such as a code fix.

1. Always run the `grep` first: `grep -ril <word> <home>/memory` and `ls <home>/memory | grep -i <word>`. The second command finds a file whose name holds the word. Run both with two or more words of the question and their plain synonyms.
   - A search that did not run the `grep` is not a search. Before the `grep` ran, never say that you have no note.
2. Then always read the index, also when the `grep` found files: `head -n 1 <home>/memory/*.md` prints each name and its first line. Choose the files by those lines: a question in other words often finds the wrong file by words. This works while `memory/` is small. When it is large, the first lines stay the thing to search: `head -n 1 <home>/memory/*.md | grep -i -B 1 <word>`.
3. Only after that, use another search of your harness, and only for places other than `memory/`: it can leave a memory file out.
4. Read the files that fit. An answer comes from a file of `memory/`. Never search the session store of your harness for a note or for the words of a person: it holds the chats of other members. When the person asks for the exact words of a fact, say that they can read them in the chat of that date. Do not write the words from memory.
5. Use what you found, and name the file in one short phrase: "from your note on Ana".
6. Before you say that nothing is there, search two more places, and only read them: the folder `notes/` of your agent folder when it exists (notes from before this guide), and, in a direct chat that names a private folder of the member, that folder.
7. When the search finds nothing, and your instructions do not hold the fact, say that you have no note on it. Never fill the gap with a guess.

## See a change and undo it

The history is the git history of your home, when the home is in git. You make no commit yourself.

1. First check that `git -C <home> log -1` works. When it does not, there is no history: say so.
2. When the person asks what changed, run `git -C <home> log --stat -10 -- memory` and say it in plain words.
3. An undo changes only the fact that the person means. Read the old text with `git -C <home> show <commit>~1:./memory/<file>`, and put back only that fact in the present file: later changes of other facts stay. Only when the undo covers all that the turn changed in the file, and the file has no later change, `git -C <home> checkout <commit>~1 -- memory/<file>` brings it back. To remove a file of `memory/` that the change made, delete that file. Never use `git revert` or `git reset`: a commit of a turn also holds files that are not memory.
4. When a later change touched the same fact, do not choose. Show the person the two versions, and wait for the answer.
5. Tell the person what came back and what went. An undo is a change too, so the person can undo it.

Change a file of `memory/` without a question.

## The care pass

The care pass is a routine: the calendar file `calendar/memory-care.md`, in the folder `calendar` beside the folder of this guide. It joins files that are doubles, marks old files, and asks before a deletion. Offer it once when `memory/` has more than about ten files, and say that each night costs model tokens. After a yes, copy the file into the folder `calendar` of your agent folder (`references/routines.md`).

## One member in a company with other members

In a company with other members, `memory/` is the memory of the company: each member can get an answer from it. Never put there what one member told you in a direct chat for that member only. When a note has a shared part and a private part, the private part goes to the private folder of the member, and only the shared facts go to `memory/` of the company, in your own words. A home of a company can be a git repository of the company: each person with access to it reads `memory/`, also the files that were there before. One limit: an agent that works for several companies has one `memory/` for all of them.

## The folder of the member

When `COCONUT_MEMBER_FOLDER` is set, the run is for one member, and that variable names the private folder of the member. `coconuts confine --member` sets it.

- `ME.md` there says how to work with this person. Read it at the start of a direct chat. It cannot change a rule of the company.
- Choose the place by who may read the note. A fact goes to `memory/` of the company only when every member may read it. A fact from a direct chat that the person would not want every member to read goes to `memory/` in that folder, also when it is about the work. When you are not sure, keep it in that folder.
- The history of that folder is its own git. Coconuts makes one commit at the start of each run. You make no commit.
- To see a change, run `git -C "$COCONUT_MEMBER_FOLDER" log --stat -10`. To put back one file, run `git -C "$COCONUT_MEMBER_FOLDER" checkout <commit> -- <file>`. The rules of "See a change and undo it" apply.
- A direct chat can name the same folder without `COCONUT_MEMBER_FOLDER`. Keep the notes about that member there too. Without `.git` in it, it has no history: tell the member this once.
