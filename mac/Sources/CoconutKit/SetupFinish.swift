import CryptoKit
import Foundation

/// The end of the set-up of a Mac, after the space and the iPhone: the skills in the agent folder, the key of the
/// model, and GitHub. The guide `skills/coconut/references/set-up-a-mac.md` runs these commands from its first step to
/// its last, and the setup window starts Claude Code with that guide (SetupGuide).

// The skills

/// The skills that ship in the install folder (`<install>/skills/<name>/SKILL.md`), and their copies in the folder of
/// an agent (`<agent folder>/skills/<name>/`). The agent reads its own copy, and a person can change it there.
public enum Skills {
    public struct Item: Equatable, Sendable, Encodable {
        public var name: String
        /// After an install: copied, updated or kept. In a list: installed, missing, older or changed.
        public var state: String
        /// Why a skill was kept: current (it is what the install ships) or changed (a person changed it).
        public var reason: String?

        public init(name: String, state: String, reason: String? = nil) {
            self.name = name
            self.state = state
            self.reason = reason
        }
    }

    /// The record of what Coconuts copied, in the `skills` folder of the agent: the digest of each skill as copied. A
    /// copy that still has that digest was not changed by a person, so a newer skill of the install replaces it.
    static let record = ".coconut-skills.json"

    public static func shippedFolder(_ install: Install) -> URL { install.root.appendingPathComponent("skills", isDirectory: true) }

    /// The names of the skills of the install, in order.
    public static func shipped(install: Install, fileManager: FileManager = .default) -> [String] {
        let names = (try? fileManager.contentsOfDirectory(atPath: shippedFolder(install).path)) ?? []
        return names.filter { name in
            !name.hasPrefix(".") && fileManager.fileExists(atPath: shippedFolder(install).appendingPathComponent(name)
                .appendingPathComponent("SKILL.md").path)
        }.sorted()
    }

    /// The files of one skill folder by their path in it, without hidden files: a `.env` beside a skill is the
    /// person's own. Nil for a folder that is a link or holds a link: Coconuts follows none.
    static func files(of folder: URL, fileManager: FileManager = .default) -> [String: Data]? {
        guard (try? fileManager.destinationOfSymbolicLink(atPath: folder.path)) == nil,
              let names = fileManager.subpaths(atPath: folder.path) else { return nil }
        var found: [String: Data] = [:]
        for name in names where !name.split(separator: "/").contains(where: { $0.hasPrefix(".") }) {
            let path = folder.appendingPathComponent(name).path
            guard let kind = (try? fileManager.attributesOfItem(atPath: path))?[.type] as? FileAttributeType else { return nil }
            if kind == .typeSymbolicLink { return nil }
            if kind == .typeRegular {
                guard let data = fileManager.contents(atPath: path) else { return nil }
                found[name] = data
            }
        }
        return found
    }

    static func digest(_ files: [String: Data]) -> String {
        var hash = SHA256()
        for name in files.keys.sorted() {
            hash.update(data: Data("\(name)\u{0}\(files[name]!.count)\u{0}".utf8))
            hash.update(data: files[name]!)
        }
        return hash.finalize().map { String(format: "%02x", $0) }.joined()
    }

    static func readRecord(_ skills: URL) -> [String: String] {
        (ProcessFiles.jsonObject(at: skills.appendingPathComponent(record))?["copied"] as? [String: String]) ?? [:]
    }

    /// Each skill of the install, with the state of its copy in the agent folder. It changes nothing.
    public static func list(install: Install, folder: URL, fileManager: FileManager = .default) -> [Item] {
        let skills = folder.appendingPathComponent("skills", isDirectory: true), copied = readRecord(skills)
        return shipped(install: install).map { name in
            let target = skills.appendingPathComponent(name, isDirectory: true)
            guard fileManager.fileExists(atPath: target.path) else { return Item(name: name, state: "missing") }
            let new = files(of: shippedFolder(install).appendingPathComponent(name)).map(digest)
            guard let old = files(of: target).map(digest) else { return Item(name: name, state: "changed") }
            return Item(name: name, state: old == new ? "installed" : copied[name] == old ? "older" : "changed")
        }
    }

    /// Copy each skill of the install into `<folder>/skills/`. A skill that is not there is copied. A copy that is what
    /// the install ships is kept. A copy that Coconuts made and nobody changed is updated. A copy that a person changed
    /// is kept, and so is each hidden file. A failure is a TeamFailure, and the skills before it stay copied.
    public static func install(install: Install, folder: URL, fileManager: FileManager = .default) throws -> [Item] {
        var directory: ObjCBool = false
        guard fileManager.fileExists(atPath: folder.path, isDirectory: &directory), directory.boolValue else {
            throw TeamFailure("The agent folder \(folder.path) is not there. Run coconuts setup company first, or give --folder.")
        }
        let names = shipped(install: install)
        guard !names.isEmpty else {
            throw TeamFailure("The install folder \(install.root.path) has no skills. Run coconuts update, then try again.")
        }
        let skills = folder.appendingPathComponent("skills", isDirectory: true)
        guard (try? fileManager.destinationOfSymbolicLink(atPath: skills.path)) == nil else {
            throw TeamFailure("\(skills.path) is a link. Coconuts copies skills only into a folder. Nothing changed.")
        }
        var copied = readRecord(skills), items: [Item] = []
        func write(_ new: [String: Data], to target: URL) throws {
            for (name, data) in new {
                let file = target.appendingPathComponent(name)
                try fileManager.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
                try data.write(to: file, options: .atomic)
            }
        }
        do {
            try fileManager.createDirectory(at: skills, withIntermediateDirectories: true)
            for name in names {
                let target = skills.appendingPathComponent(name, isDirectory: true)
                guard let new = files(of: shippedFolder(install).appendingPathComponent(name)) else { continue }
                if !fileManager.fileExists(atPath: target.path) {
                    try write(new, to: target)
                    copied[name] = digest(new)
                    items.append(Item(name: name, state: "copied"))
                } else if let old = files(of: target), digest(old) == digest(new) {
                    copied[name] = digest(new)
                    items.append(Item(name: name, state: "kept", reason: "current"))
                } else if let old = files(of: target), copied[name] == digest(old) {
                    // Nobody changed the copy: the files that the install no longer ships go, and the new ones come.
                    for gone in old.keys where new[gone] == nil {
                        try fileManager.removeItem(at: target.appendingPathComponent(gone))
                    }
                    try write(new, to: target)
                    copied[name] = digest(new)
                    items.append(Item(name: name, state: "updated"))
                } else {
                    items.append(Item(name: name, state: "kept", reason: "changed"))
                }
            }
            let data = try JSONSerialization.data(withJSONObject: ["copied": copied], options: [.prettyPrinted, .sortedKeys])
            try data.write(to: skills.appendingPathComponent(record), options: .atomic)
        } catch {
            throw TeamFailure("Coconuts could not copy the skills into \(skills.path): \(error.localizedDescription)")
        }
        return items
    }

    /// One line for a person or an agent.
    public static func line(_ item: Item, folder: URL) -> String {
        let place = folder.appendingPathComponent("skills").appendingPathComponent(item.name).path
        switch (item.state, item.reason) {
        case ("copied", _): return "\(item.name): copied to \(place)."
        case ("updated", _): return "\(item.name): updated. Nobody changed the copy in \(place)."
        case ("kept", "changed"?): return "\(item.name): kept. A person changed \(place), so Coconuts did not replace it."
        case ("kept", _): return "\(item.name): kept. \(place) is current."
        case ("installed", _): return "\(item.name): installed and current."
        case ("older", _): return "\(item.name): installed, and the install has a newer one. Run: coconuts skills install"
        case ("changed", _): return "\(item.name): installed, and a person changed it. Coconuts does not replace it."
        default: return "\(item.name): not installed. Run: coconuts skills install"
        }
    }
}

// The runner

extension Launch {
    /// `python -m coconut.runner <words> --data-dir <data>`: the commands of the runner (backend/coconut/runner),
    /// which knows each harness. The tool and the window know none.
    public static func runner(install: Install, python: URL, environment: [String: String], arguments: [String]) -> Launch {
        var environment = environment
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        return Launch(executable: python,
                      arguments: [python.path, "-m", "coconut.runner"] + arguments + ["--data-dir", install.data.path],
                      environment: environment, directory: install.backend, standardOutput: nil, standardError: nil)
    }

    /// Run the program, wait at most `seconds`, and return its status and what it printed. Nil when it did not start
    /// or did not end in time: then it is stopped.
    func output(seconds: Int = 8) -> (status: Int32, text: String)? {
        let process = Process(), output = Pipe()
        process.executableURL = executable
        process.arguments = Array(arguments.dropFirst())
        process.environment = environment
        process.currentDirectoryURL = directory
        process.standardInput = FileHandle.nullDevice
        process.standardOutput = output
        process.standardError = FileHandle.nullDevice
        let finished = DispatchSemaphore(value: 0)
        process.terminationHandler = { _ in finished.signal() }
        guard (try? process.run()) != nil else { return nil }
        if finished.wait(timeout: .now() + .seconds(seconds)) == .timedOut {
            process.terminate()
            return nil
        }
        let data = output.fileHandleForReading.readDataToEndOfFile()
        return (process.terminationStatus, String(decoding: data, as: UTF8.self))
    }
}

/// The chosen harness of this Mac, as the runner says it (`python -m coconut.runner status --brief`). The window asks
/// every two seconds: the runner reads files, and asks a harness that signs in by itself at most once a minute. `key`
/// is true or false, never the key.
public struct RunnerFacts: Equatable, Sendable, Decodable {
    /// Nil when the runner is off.
    public var harness: String?
    public var label: String?
    public var installed: Bool?
    public var takesKey: Bool?
    public var key: Bool?
    /// The file of the agent folder that says who the agent is, and whether it is there.
    public var persona: String?
    public var personaThere: Bool?
    /// Whether the harness is signed in: it has its key, or its own login. Nil when nobody knows.
    public var signedIn: Bool?
    /// How a person signs the harness in, in the words of the harness.
    public var signIn: String?
    /// The agent folders for which an adapter outside Coconuts answers. The runner takes no turn there.
    public var outside: [String]?

    enum CodingKeys: String, CodingKey {
        case harness, label, installed, key, persona, outside, takesKey = "takes_key", personaThere = "persona_there"
        case signedIn = "signed_in", signIn = "sign_in"
    }

    public init(harness: String?, label: String?, installed: Bool?, takesKey: Bool?, key: Bool?, persona: String?,
                personaThere: Bool?, signedIn: Bool? = nil) {
        self.signedIn = signedIn ?? (takesKey == true ? key : nil)
        self.harness = harness
        self.label = label
        self.installed = installed
        self.takesKey = takesKey
        self.key = key
        self.persona = persona
        self.personaThere = personaThere
    }

    /// True when the harness can answer: it is on this Mac, and it has the key that it takes or is signed in.
    public var canAnswer: Bool { harness != nil && installed == true && (takesKey == true ? key == true : signedIn == true) }

    /// Nil when Python did not start or the backend does not know `--brief`.
    public static func read(install: Install, python: URL, home: String?, environment: [String: String]) -> RunnerFacts? {
        let launch = Launch.runner(install: install, python: python, environment: environment,
                                   arguments: ["status", "--brief"] + (home.map { ["--home", $0] } ?? []))
        guard let answer = launch.output(), answer.status == 0 else { return nil }
        return try? JSONDecoder().decode(RunnerFacts.self, from: Data(answer.text.utf8))
    }

    /// After `use <harness>`: the service reads the setting when it starts. When the login item runs the service of
    /// this install, wait for the running turns, start it again, and wait until it says the harness. A service of a
    /// preview, or of another install, is never started again from here. Return false when a restart failed.
    public static func restart(install: Install, harness: String?, control: ServiceControl = .loginItem,
                               say: (String) -> Void) -> Bool {
        let record = install.data.appendingPathComponent("process.json")
        func serves() -> Bool { ProcessFiles.jsonObject(at: record)?["harness"] as? String == harness }
        let running = ProcessFiles.pid(in: record).flatMap { ProcessFiles.alive($0) ? $0 : nil }
        guard !PreviewRequest.isMarked(install), let job = control.job(), job == running else {
            say(running == nil ? "The service does not run now. It reads the setting when it starts."
                : "The login item of Coconuts does not run this service. Start the service again yourself: it reads the "
                    + "setting when it starts.")
            return true
        }
        if serves() {
            say("The running service has this setting already. Coconuts did not start it again.")
            return true
        }
        guard TeamPhones.drain(install: install, record: record, say: say) else {
            say("The turns of the agents did not end, so Coconuts did not start the service again. Run the command again later.")
            return false
        }
        guard control.restart() else {
            say("launchctl did not start the service again. Run the command again.")
            return false
        }
        for _ in 0..<30 {
            sleep(1)
            if let now = control.job(), now != job, ProcessFiles.pid(in: record) == now, serves() {
                say("Coconuts started the service again with this setting.")
                return true
            }
        }
        say("The service did not start again in 30 seconds. Look in \(install.logs.path)/error.log.")
        return false
    }
}

// GitHub

/// GitHub on this Mac, for the agent: the `gh` command, the account that it is signed in as, and the repository that
/// holds the work of the space. Coconuts signs nobody in and reads no token: a person runs `gh auth login`.
public struct GitHubFacts: Equatable, Sendable, Encodable {
    /// The path of `gh`, or nil when this Mac does not have it.
    public var gh: String?
    /// The login name that `gh api user` answers, or nil when `gh` is signed out or GitHub does not answer.
    public var login: String?
    /// `<owner>/<name>`, from `github.json` of the agent folder.
    public var repository: String?
    /// False when nobody asked `gh`: then `gh` and `login` say nothing.
    public var asked = false

    public init(gh: String? = nil, login: String? = nil, repository: String? = nil) {
        self.gh = gh
        self.login = login
        self.repository = repository
    }

    public var ready: Bool { gh != nil && login != nil && repository != nil }

    enum CodingKeys: String, CodingKey { case gh, login, repository, ready, asked }

    /// A field with no value is null in the JSON, so a reader sees which one is missing.
    public func encode(to encoder: Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(gh, forKey: .gh)
        try container.encode(login, forKey: .login)
        try container.encode(repository, forKey: .repository)
        try container.encode(asked ? ready : nil, forKey: .ready)
        try container.encode(asked, forKey: .asked)
    }

    /// The setting of a space: one file in the folder of its agent, which the agent reads.
    public static func file(folder: URL) -> URL { folder.appendingPathComponent("github.json") }

    public static func repository(folder: URL) -> String? {
        (ProcessFiles.jsonObject(at: file(folder: folder))?["repository"] as? String).flatMap { isRepository($0) ? $0 : nil }
    }

    public static func isRepository(_ text: String) -> Bool {
        text.range(of: #"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9._-]{1,100}$"#, options: .regularExpression) != nil
    }

    /// `coconuts github use <owner>/<name>`: write the setting. The other fields of the file stay.
    public static func use(_ repository: String, folder: URL, fileManager: FileManager = .default) throws {
        guard isRepository(repository) else {
            throw TeamFailure(lines: ["Give the repository as <owner>/<name>, for example ada/engine."], status: 64)
        }
        var directory: ObjCBool = false
        guard fileManager.fileExists(atPath: folder.path, isDirectory: &directory), directory.boolValue else {
            throw TeamFailure("The agent folder \(folder.path) is not there. Run coconuts setup company first.")
        }
        var fields = ProcessFiles.jsonObject(at: file(folder: folder)) ?? [:]
        fields["repository"] = repository
        do {
            let data = try JSONSerialization.data(withJSONObject: fields, options: [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes])
            try (data + Data("\n".utf8)).write(to: file(folder: folder), options: .atomic)
        } catch {
            throw TeamFailure("Coconuts could not write \(file(folder: folder).path): \(error.localizedDescription)")
        }
    }

    /// Find `gh` and ask it who is signed in (`gh api user --jq .login`, as docs/install-and-update.md says). It asks
    /// GitHub, so a caller does not run it every second. It waits at most 15 seconds.
    public static func account(loginPath: String?, environment: [String: String]) -> GitHubFacts {
        var none = GitHubFacts()
        none.asked = true
        guard let gh = CommandFinder.locate("gh", loginPath: loginPath) else { return none }
        let process = Process(), output = Pipe()
        process.executableURL = gh
        process.arguments = ["api", "user", "--jq", ".login"]
        var environment = environment
        environment["GH_PROMPT_DISABLED"] = "1"
        environment["GH_NO_UPDATE_NOTIFIER"] = "1"
        process.environment = environment
        process.standardInput = FileHandle.nullDevice
        process.standardOutput = output
        process.standardError = FileHandle.nullDevice
        let finished = DispatchSemaphore(value: 0)
        process.terminationHandler = { _ in finished.signal() }
        none.gh = gh.path
        guard (try? process.run()) != nil else { return none }
        if finished.wait(timeout: .now() + .seconds(15)) == .timedOut {
            process.terminate()
            return none
        }
        let text = String(decoding: output.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self)
            .trimmingCharacters(in: .whitespacesAndNewlines)
        let known = process.terminationStatus == 0 && text.range(of: #"^[A-Za-z0-9-]{1,60}$"#, options: .regularExpression) != nil
        none.login = known ? text : nil
        return none
    }

    public func lines() -> [String] {
        [
            gh.map { "gh: \($0)" } ?? "gh: not found. Install it with Homebrew: brew install gh",
            gh == nil ? "Signed in: unknown"
                : login.map { "Signed in as: \($0)" } ?? "Signed in: no. Run it yourself in Terminal: gh auth login",
            repository.map { "Repository: \($0)" } ?? "Repository: none. Run: coconuts github use <owner>/<name>",
        ]
    }
}

/// Where a command of a person's shell is: each folder of the PATH of the login shell, then the places of Homebrew.
public enum CommandFinder {
    public static func locate(_ name: String, loginPath: String?, more: [URL] = [],
                              fileManager: FileManager = .default) -> URL? {
        let folders = (loginPath ?? "").split(separator: ":").map(String.init).filter { $0.hasPrefix("/") }
        let places = folders.map { URL(fileURLWithPath: $0).appendingPathComponent(name) } + more + [
            URL(fileURLWithPath: "/opt/homebrew/bin/\(name)"), URL(fileURLWithPath: "/usr/local/bin/\(name)"),
        ]
        return places.first { fileManager.isExecutableFile(atPath: $0.path) }
    }
}

// The guide

/// The file of an agent folder that says who the agent is, at the start: `coconuts agent folder`. The text ships with
/// the skills, the runner names the file, and a file that is there stays as it is.
public enum AgentFolder {
    public static func template(install: Install) -> URL {
        install.root.appendingPathComponent("skills/coconut/references/starter-persona.md")
    }

    /// The text of the starter for this agent. A line that names a member goes when nobody knows the member.
    static func text(template: String, agent: String, space: String, member: String?) -> String {
        var text = template.replacingOccurrences(of: "<agent>", with: agent).replacingOccurrences(of: "<space>", with: space)
        text = member.map { text.replacingOccurrences(of: "<member_name>", with: $0) }
            ?? text.replacingOccurrences(of: " You work for <member_name>.", with: "")
        return text
    }

    /// Write the starter into the folder of the agent of `status`, when the file is not there. Return the file and
    /// whether this call wrote it. It writes nothing for an agent that an outside adapter answers, and follows no link.
    public static func prepare(status: SetupStatus, install: Install, fileManager: FileManager = .default) throws
        -> (file: URL, made: Bool) {
        guard let folder = status.agentFolder, let agent = status.agent else {
            throw TeamFailure("This Mac has no agent yet. Run coconuts setup company first.")
        }
        guard !status.outsideAdapter else {
            throw TeamFailure("A program of your own runs the agent in \(folder). Coconuts writes nothing into that folder.")
        }
        guard let name = status.runner?.persona, !name.isEmpty, !name.contains("/") else {
            throw TeamFailure("The runner of Coconuts is off, or it did not answer, so Coconuts does not know which file to write.")
        }
        let file = URL(fileURLWithPath: folder, isDirectory: true).appendingPathComponent(name)
        if (try? fileManager.attributesOfItem(atPath: file.path)) != nil { return (file, false) }
        guard let template = try? String(contentsOf: template(install: install), encoding: .utf8) else {
            throw TeamFailure("This Coconuts has no starter text. Run coconuts update, then try again.")
        }
        let data = Data(text(template: template, agent: agent, space: status.space ?? "", member: status.memberName).utf8)
        // A new file only, and never through a link.
        let descriptor = open(file.path, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0o644)
        guard descriptor >= 0 else {
            throw TeamFailure("Coconuts could not write \(file.path): \(String(cString: strerror(errno)))")
        }
        let handle = FileHandle(fileDescriptor: descriptor, closeOnDealloc: true)
        do { try handle.write(contentsOf: data) } catch {
            throw TeamFailure("Coconuts could not write \(file.path): \(error.localizedDescription)")
        }
        return (file, true)
    }
}

// The guide

/// The guide that finishes the set-up, and the start of Claude Code with it in Terminal. Coconuts opens a `.command`
/// file, as a person does with a double click: that needs no permission of macOS, and a script that drives Terminal
/// (`osascript`) needs the permission to control another app.
public enum SetupGuide {
    /// Where a person gets Claude Code.
    public static let installPage = URL(string: "https://code.claude.com/docs/en/setup")!

    public static func file(install: Install) -> URL {
        install.root.appendingPathComponent("skills/coconut/references/set-up-a-mac.md")
    }

    /// The folder where Claude Code starts: only Coconuts writes there, and only this account reads it. It is not the
    /// folder of the agent, whose files the agent writes: Claude Code reads the rules and the settings of the folder
    /// where it starts.
    public static func folder(_ install: Install) -> URL { install.data.appendingPathComponent("setup-guide", isDirectory: true) }
    static func processFile(_ install: Install) -> URL { folder(install).appendingPathComponent("pid") }

    /// The one message that Claude Code starts with.
    public static func prompt(install: Install, tool: URL) -> String {
        "Read the guide \(file(install: install).path) and do it on this Mac, from its first step to its last. "
            + "The command of Coconuts is \(tool.path). Ask me only what the guide tells you to ask."
    }

    /// The commands of the `coconut` tool that the guide runs, each as it is written there. Claude Code asks the
    /// person before each other command, also before another command of the tool. `--take-over` is in none, and
    /// `setup company` is alone (and `setup space`, its earlier name): with a name or a folder of the person's choice, Claude Code asks.
    public static let commands = [
        "setup --json", "setup --json --github", "setup company", "setup space", "skills install", "skills list", "skills list --json", "agent folder", "agent status",
        "agent status --json", "agent key --stdin", "agent use claude-code", "github status", "github status --json",
        "github use *",
    ]

    /// The rules of `--allowedTools`, in the form of the permission rules of Claude Code: a command as written, with
    /// ` *` at the end for the words after it, and `//` before an absolute path of a file to read.
    /// The tool has two names in its folder, `coconuts` and the earlier `coconut`, and the guide can use either.
    public static func allowed(install: Install, tool: URL) -> [String] {
        let folder = tool.deletingLastPathComponent()
        let names = ["coconut", "coconuts"].contains(tool.lastPathComponent) ? ["coconut", "coconuts"] : [tool.lastPathComponent]
        return names.flatMap { name in commands.map { "Bash(\(folder.appendingPathComponent(name).path) \($0))" } }
            + ["Read(/\(Skills.shippedFolder(install).path)/**)"]
    }

    /// The script of the `.command` file. Claude Code starts in `folder(install)`, reads only the settings of the
    /// person (`--setting-sources user`), and gets no folder to write in: each change is a command of the tool.
    /// A folder that is not the standard one (a preview) goes to the tool in COCONUT_INSTALL_DIR.
    public static func script(claude: URL, install: Install, tool: URL, standard: Bool) -> String {
        let word = { (text: String) in "'" + text.replacingOccurrences(of: "'", with: "'\\''") + "'" }
        return ([
            "#!/bin/sh",
            "# Coconuts wrote this file. It starts Claude Code with the guide that finishes the set-up of this Mac.",
            // The process ID and its start: an ID alone can name another program later. `ps` writes the start in
            // the language of its environment, so both reads of it are in the C locale (runs).
            "printf '%s\\t%s\\n' \"$$\" \"$(LC_ALL=C /bin/ps -o lstart= -p $$)\" > \(word(processFile(install).path))",
        ] + (standard ? [] : ["export COCONUT_INSTALL_DIR=\(word(install.root.path))"]) + [
            "cd \(word(folder(install).path)) || exit 1",
            "exec \(word(claude.path)) \(word(prompt(install: install, tool: tool))) --setting-sources user "
                + "--allowedTools \(allowed(install: install, tool: tool).map(word).joined(separator: " "))",
            "",
        ]).joined(separator: "\n")
    }

    /// Write the `.command` file and return it. A failure is a TeamFailure.
    public static func write(claude: URL, install: Install, tool: URL, standard: Bool,
                             fileManager: FileManager = .default) throws -> URL {
        guard fileManager.isReadableFile(atPath: file(install: install).path) else {
            throw TeamFailure("This Coconuts has no guide for the set-up yet. Update Coconuts, then try again.")
        }
        let file = self.folder(install).appendingPathComponent("Finish the set-up of Coconut.command")
        do {
            try fileManager.createDirectory(at: self.folder(install), withIntermediateDirectories: true,
                                            attributes: [.posixPermissions: 0o700])
            try fileManager.setAttributes([.posixPermissions: 0o700], ofItemAtPath: self.folder(install).path)
            try? fileManager.removeItem(at: processFile(install))
            try Data(script(claude: claude, install: install, tool: tool, standard: standard).utf8)
                .write(to: file, options: .atomic)
            try fileManager.setAttributes([.posixPermissions: 0o700], ofItemAtPath: file.path)
        } catch {
            throw TeamFailure("Coconuts could not write \(file.path): \(error.localizedDescription)")
        }
        return file
    }

    /// True while the Claude Code that the last `.command` file started still runs: the process of the file is
    /// alive and started when the file says.
    public static func runs(install: Install) -> Bool {
        guard let text = try? String(contentsOf: processFile(install), encoding: .utf8) else { return false }
        let parts = text.trimmingCharacters(in: .whitespacesAndNewlines).split(separator: "\t", maxSplits: 1).map(String.init)
        guard parts.count == 2, let pid = Int32(parts[0]), ProcessFiles.alive(pid) else { return false }
        let launch = Launch(executable: URL(fileURLWithPath: "/bin/ps"), arguments: ["ps", "-o", "lstart=", "-p", "\(pid)"],
                            environment: ["LC_ALL": "C"], directory: URL(fileURLWithPath: "/"))
        guard let answer = launch.output(seconds: 3), answer.status == 0 else { return false }
        return answer.text.trimmingCharacters(in: .whitespacesAndNewlines) == parts[1].trimmingCharacters(in: .whitespaces)
    }
}

/// The words of `coconuts skills`, `coconuts agent` and `coconuts github`: the positional words, the options with a
/// value, and the flags. A word that the command does not take is a TeamFailure with status 64.
public struct FinishWords: Equatable, Sendable {
    public var positional: [String] = []
    public var options: [String: String] = [:]
    public var flags: Set<String> = []

    public static func parse(_ arguments: [String], options allowed: Set<String>, flags: Set<String>,
                             usage: String) throws -> FinishWords {
        var words = FinishWords(), index = 0
        let refusal = TeamFailure(lines: [usage], status: 64)
        while index < arguments.count {
            let word = arguments[index]
            index += 1
            if allowed.contains(word) {
                guard index < arguments.count, !arguments[index].isEmpty, !arguments[index].hasPrefix("--"),
                      words.options[word] == nil else { throw refusal }
                words.options[word] = arguments[index]
                index += 1
            } else if flags.contains(word) {
                guard words.flags.insert(word).inserted else { throw refusal }
            } else if word.hasPrefix("-") {
                throw refusal
            } else {
                words.positional.append(word)
            }
        }
        return words
    }
}
