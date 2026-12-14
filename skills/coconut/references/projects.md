# Projects of a company

A project is a part of a company for one business or one product of it, such as one of two products. The company
keeps its projects as a setting (`settings.projects` of `coconuts company settings --json`, each `{id, name}`); there is
no fixed list in the code.

- Add or rename one: `coconuts company settings set project.<id> '<name>'`. An ID is a-z, 0-9 and -, up to 32
  characters; a name is up to 40. A company has at most 20 projects.
- Remove one: `coconuts company settings set project.<id> remove`. Its folder and its chats stay; the chats show no
  project any more.
- The folder of a project is `projects/<id>` in the folder of the company, and the Mac makes it. A company with no folder
  of its own cannot have projects: the service says so.

A member may start a new chat in a project, or in none. A chat keeps its project. In each turn of such a chat, the
rules name the project and its folder: keep the notes, the files and the work of the project in that folder, and read
there first. A chat with no project works as before.
