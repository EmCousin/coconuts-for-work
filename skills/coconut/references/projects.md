# Projects of a space

A project is a part of a space for one business or one product of it, such as a company with two products. The space
keeps its projects as a setting (`settings.projects` of `coconuts space settings --json`, each `{id, name}`); there is
no fixed list in the code.

- Add or rename one: `coconuts space settings set project.<id> '<name>'`. An ID is a-z, 0-9 and -, up to 32
  characters; a name is up to 40. A space has at most 20 projects.
- Remove one: `coconuts space settings set project.<id> remove`. Its folder and its chats stay; the chats show no
  project any more.
- The folder of a project is `projects/<id>` in the folder of the space, and the Mac makes it. A space with no folder
  of its own cannot have projects: the service says so.

A member may start a new chat in a project, or in none. A chat keeps its project. In each turn of such a chat, the
rules name the project and its folder: keep the notes, the files and the work of the project in that folder, and read
there first. A chat with no project works as before.
