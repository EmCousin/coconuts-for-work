import Foundation
import SQLite3

/// The set-up of Coconuts on a Mac, as the setup window of Coconut.app and `coconuts setup` both do it: the install, the
/// space with its agent, and the iPhone. Each step is a function here, so a person in the window and an agent in a
/// terminal take the same path.

// The service of a preview

/// `Coconut.app --preview <folder>`: the setup window on a scratch folder, for work on the window. A preview registers
/// no login item, starts no Sparkle, writes no preference of the app, and runs the service as its own child on its own
/// ports. `--preview-fixture <step>[:<state>]` draws one step in one state with no service at all.
public struct PreviewRequest: Equatable, Sendable {
    public static let folderArgument = "--preview"
    public static let fixtureArgument = "--preview-fixture"
    public static let relayArgument = "--preview-relay"
    public static let appearanceArgument = "--preview-appearance"
    public static let snapshotArgument = "--preview-snapshot"
    public static let autoArgument = "--preview-auto"
    /// scripts/deploy.py reads it: the install starts and stops no service.
    public static let environmentKey = "COCONUT_PREVIEW"

    public var folder: URL?
    public var fixture: String?
    /// A relay on this Mac (`http://127.0.0.1:<port>`), so a preview makes no space on the relay of Coconuts.
    public var relay: String?
    /// "light" or "dark", for a screenshot.
    public var appearance: String?
    /// The path of a PNG: the app writes a picture of its window there, then quits.
    public var snapshot: String?
    /// The window presses the main button of each step by itself, so the whole set-up runs with no click.
    public var auto = false

    public enum Failure: Error, Equatable, CustomStringConvertible {
        case noFolder, outsideHome(String), installFolder(String), notNew(String), relay

        public var description: String {
            switch self {
            case .noFolder: "Give a folder after --preview, or a step after --preview-fixture."
            case .outsideHome(let path): "The preview folder \(path) must be inside your home folder."
            case .installFolder(let path): "\(path) is the install folder of Coconuts on this Mac. Give another folder."
            case .notNew(let path):
                "\(path) is not a folder of a preview. Give a folder that does not exist yet, or one that a preview made."
            case .relay: "The relay of a preview is on this Mac: http://127.0.0.1:<port>."
            }
        }
    }

    /// The real path of a folder: `..` and each symbolic link resolved, also when its last parts do not exist yet.
    static func real(_ url: URL) -> String {
        var current = url.standardizedFileURL
        var rest: [String] = []
        while current.path != "/", !FileManager.default.fileExists(atPath: current.path) {
            rest.insert(current.lastPathComponent, at: 0)
            current = current.deletingLastPathComponent()
        }
        var base = current.path
        if let resolved = realpath(current.path, nil) {
            base = String(cString: resolved)
            free(resolved)
        }
        return ([base == "/" ? "" : base] + rest).joined(separator: "/")
    }

    /// The mark of a folder that a preview made. The app writes it before anything else goes into the folder.
    public static func mark(_ install: Install) -> URL { install.root.appendingPathComponent(".runtime/preview") }

    public static func isMarked(_ install: Install) -> Bool {
        var directory: ObjCBool = false
        let path = mark(install).path
        return FileManager.default.fileExists(atPath: path, isDirectory: &directory) && !directory.boolValue
            && (try? FileManager.default.destinationOfSymbolicLink(atPath: path)) == nil
    }

    /// Write the mark into a folder that `parse` accepted. Throws when the folder cannot take it.
    public static func writeMark(_ install: Install) throws {
        let file = mark(install)
        try FileManager.default.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        if !isMarked(install) { try Data("A preview of Coconut.app made this folder.\n".utf8).write(to: file) }
    }

    /// True for the address of a relay on this Mac: http://127.0.0.1:<port>.
    public static func isLocal(relay: String?) -> Bool {
        guard let relay, let url = URLComponents(string: relay) else { return false }
        return url.scheme == "http" && url.host == "127.0.0.1" && url.port != nil
    }

    /// The one rule for the relay of a preview: on a folder with the mark, each work that contacts a relay goes only
    /// to a relay on this Mac. `relay` is the relay that the work would use, nil for the relay of Coconuts. The relay
    /// of Coconuts limits the new spaces and routes of one network, and a preview must never count there.
    /// A route that the folder holds from an earlier run counts too: the phones and the sidecar use its relay.
    public static func checkRelay(install: Install, relay: String?) throws {
        guard isMarked(install) else { return }
        if !isLocal(relay: relay) { throw TeamFailure(relayRefusal) }
        if let stored = storedRelay(install), !isLocal(relay: stored) { throw TeamFailure(routeRefusal) }
    }

    /// The relay of the route that the folder holds (`tunnel/route.json`), or nil without a route.
    public static func storedRelay(_ install: Install) -> String? {
        let file = install.tunnel.appendingPathComponent("route.json")
        guard FileManager.default.fileExists(atPath: file.path) else { return nil }
        // A route that nobody can read is not a route on this Mac.
        return ProcessFiles.jsonObject(at: file)?["relay"] as? String ?? "unreadable"
    }

    public static let routeRefusal = "This folder is a preview, and its route of the phones is not on a relay on this "
        + "Mac. Use a new folder for the preview."

    public static let relayRefusal = "This folder is a preview, and a preview uses only a relay on this Mac. Give one: "
        + "--relay http://127.0.0.1:<port> for the tool, --preview-relay http://127.0.0.1:<port> for the app."

    /// The variables that only a preview may give to a program of Coconuts. Outside a preview they go away, so a stale
    /// variable of the session (`launchctl setenv`) never moves the ports of the service or stops an update.
    public static let variables = [environmentKey, "COCONUT_PORT", "COCONUT_TUNNEL_PORT"]

    /// The environment without the variables of a preview.
    public static func stripped(_ environment: [String: String]) -> [String: String] {
        environment.filter { !variables.contains($0.key) }
    }

    /// The environment of a program of this install: the variables of a preview stay only for a folder with the mark.
    public static func environment(_ environment: [String: String], base: [String: String], install: Install) -> [String: String] {
        var environment = stripped(environment)
        if isMarked(install) {
            for key in variables { environment[key] = base[key] }
        }
        return environment
    }

    /// Nil when the arguments ask for no preview. `standard` is the install folder of this Mac, which a preview refuses.
    public static func parse(arguments: [String], standard: Install, home: URL = Install.homeFolder()) throws -> PreviewRequest? {
        func value(_ name: String) -> String? {
            guard let index = arguments.firstIndex(of: name) else { return nil }
            return index + 1 < arguments.count ? arguments[index + 1] : ""
        }
        let folder = value(folderArgument), fixture = value(fixtureArgument)
        guard folder != nil || fixture != nil else { return nil }
        var request = PreviewRequest(fixture: fixture, relay: value(relayArgument), appearance: value(appearanceArgument),
                                     snapshot: value(snapshotArgument))
        request.auto = arguments.contains(autoArgument)
        if fixture == "" || folder == "" { throw Failure.noFolder }
        if let relay = request.relay, relay.range(of: #"^http://127\.0\.0\.1:[0-9]+$"#, options: .regularExpression) == nil {
            throw Failure.relay
        }
        if let folder {
            // The real folders: each symbolic link and each `..` resolved. The file system does not tell `Coconut`
            // from `coconut`, so the paths are compared without case.
            let root = URL(fileURLWithPath: real(URL(fileURLWithPath: (folder as NSString).expandingTildeInPath)),
                           isDirectory: true)
            let path = root.path.lowercased(), taken = real(standard.root).lowercased(), base = real(home).lowercased()
            guard path.hasPrefix(base + "/") else { throw Failure.outsideHome(root.path) }
            guard path != taken, !path.hasPrefix(taken + "/"), !taken.hasPrefix(path + "/") else {
                throw Failure.installFolder(root.path)
            }
            // A preview runs only on a folder that a preview made: a new or empty folder, or one with its mark. So it
            // never meets an install or the data of a service, whatever the path looks like.
            let found = try? FileManager.default.contentsOfDirectory(atPath: root.path)
            let exists = FileManager.default.fileExists(atPath: root.path)
            guard !exists || found?.isEmpty == true || isMarked(Install(root: root)) else { throw Failure.notNew(root.path) }
            request.folder = root
        }
        return request
    }
}

extension StatusReader {
    /// The `/health` address of the service of an install: the address of the main listener that the service wrote to
    /// `gateway/bridge.json` at its start, else the default port (host.PORT). So a service on another port
    /// (`COCONUT_PORT`) reads as running too.
    public static func healthURL(install: Install) -> URL {
        let file = install.data.appendingPathComponent("gateway/bridge.json")
        if let data = try? Data(contentsOf: file),
           let fields = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
           let address = fields["url"] as? String, let url = URL(string: address + "/health") {
            return url
        }
        return healthURL
    }
}

// The files of a process

/// The process files of the service and its relay sidecar, and the programs that a command waits for.
public enum ProcessFiles {
    public static func jsonObject(at url: URL) -> [String: Any]? {
        guard let data = try? Data(contentsOf: url) else { return nil }
        return (try? JSONSerialization.jsonObject(with: data)) as? [String: Any]
    }

    /// The `pid` of a JSON file of a process: process.json of the service, status.json of the sidecar.
    public static func pid(in url: URL) -> Int32? { (jsonObject(at: url)?["pid"] as? NSNumber)?.int32Value }

    public static func alive(_ pid: Int32) -> Bool { pid > 0 && (kill(pid, 0) == 0 || errno == EPERM) }

    /// Run a program, wait for it, and return its exit status, or -1 when it did not start. Its output goes to the
    /// terminal, or nowhere when `quiet`.
    public static func wait(_ executable: URL, _ arguments: [String], environment: [String: String]? = nil,
                            directory: URL? = nil, quiet: Bool = false) -> Int32 {
        let process = Process()
        process.executableURL = executable
        process.arguments = arguments
        if let environment { process.environment = environment }
        if let directory { process.currentDirectoryURL = directory }
        if quiet {
            process.standardOutput = FileHandle.nullDevice
            process.standardError = FileHandle.nullDevice
        }
        do {
            try process.run()
        } catch {
            return -1
        }
        process.waitUntilExit()
        return process.terminationStatus
    }

    /// The process ID of the login item of the service, or nil while it does not run.
    public static func serviceJob() -> Int32? {
        let process = Process()
        let output = Pipe()
        process.executableURL = URL(fileURLWithPath: "/bin/launchctl")
        process.arguments = ["print", "gui/\(getuid())/\(Agent.service.rawValue)"]
        process.standardOutput = output
        process.standardError = FileHandle.nullDevice
        guard (try? process.run()) != nil else { return nil }
        let text = String(decoding: output.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self)
        process.waitUntilExit()
        guard process.terminationStatus == 0 else { return nil }
        return text.split(separator: "\n").lazy.compactMap { line -> Int32? in
            let parts = line.split(separator: "=").map { $0.trimmingCharacters(in: .whitespaces) }
            return parts.count == 2 && parts[0] == "pid" ? Int32(parts[1]) : nil
        }.first
    }
}

/// Who runs the service of an install, and how to start it again. The login item of Coconut.app runs it on a Mac with
/// Coconuts. A preview of the app runs it as its own child.
public struct ServiceControl: Sendable {
    /// The process ID of the service that this control runs, or nil while it does not run.
    public var job: @Sendable () -> Int32?
    /// Stop the service and start it again. False when that did not work.
    public var restart: @Sendable () -> Bool

    public init(job: @escaping @Sendable () -> Int32?, restart: @escaping @Sendable () -> Bool) {
        self.job = job
        self.restart = restart
    }

    /// The service stops its relay sidecar on SIGTERM (server.py), and launchd starts the service again.
    public static let loginItem = ServiceControl(job: { ProcessFiles.serviceJob() }, restart: {
        ProcessFiles.wait(URL(fileURLWithPath: "/bin/launchctl"),
                          ["kickstart", "-k", "gui/\(getuid())/\(Agent.service.rawValue)"], quiet: true) == 0
    })
}

// The phones

extension TeamPhones {
    /// Why `set` stopped. The text is the line of `coconuts settings phones`.
    public enum Failure: Error, Equatable, CustomStringConvertible {
        case notInstalled(String)
        case otherInstall(job: Int32)
        case outsideLoginItem(running: Int32)
        case noPython
        case noRoute
        case noWrite(String)
        case noRemove(String, String)
        case turnsRunning
        case noRestart(job: Int32)
        case notServed(String)
        /// A preview without a relay on this Mac (PreviewRequest.checkRelay), with its sentence.
        case previewRelay(String)

        public var description: String {
            switch self {
            case .previewRelay(let line): line
            case .notInstalled(let path): "Coconuts is not installed in \(path)."
            case .otherInstall(let job):
                "The login item \(Agent.service.rawValue) runs the service of another installation of Coconuts (process "
                    + "\(job)). Coconuts changed nothing."
            case .outsideLoginItem(let running):
                "The service of this installation runs outside its login item (process \(running)). Stop it, then try "
                    + "again. Coconuts changed nothing."
            case .noPython: PythonLocator.missingLine
            case .noRoute: "Coconuts could not register a relay route. Check the network, then try again."
            case .noWrite(let path): "Coconuts could not write \(path)."
            case .noRemove(let path, let reason): "Coconuts could not remove \(path): \(reason)"
            case .turnsRunning:
                "The turns of the agents did not end, so Coconuts did not start the service again. The setting takes "
                    + "effect at the next start of the service. Run the command again later."
            case .noRestart(let job):
                "launchctl did not start the service again, so the running service (process \(job)) serves the phones as "
                    + "before. Run the command again."
            case .notServed(let problem): problem
            }
        }
    }

    public enum Outcome: Equatable, Sendable {
        /// The running service serves the setting already. Nothing changed.
        case already
        /// The setting is written, and no service runs. It reads the setting when it starts.
        case notRunning
        /// The service started again and serves the setting.
        case restarted
    }

    /// `coconuts settings phones on|off`: the phones of the members of the spaces of this Mac
    /// (backend/coconut/team_phones.py). On registers a relay route once (scripts/tunnel.py route), then writes the file
    /// of the setting. Off removes the file. The service reads the setting only when it starts, so this starts it again
    /// (`control`) and waits until the new process serves the setting: its process.json says `phones`, and with the
    /// phones on its relay sidecar child runs (backend/coconut/team_phone_relay.py). `control` must run the service of
    /// this install, else nothing changes. `say` gets each line of progress. `relay` is a relay on this Mac, for a
    /// preview.
    @discardableResult
    public static func set(_ on: Bool, install: Install, helpers: URL, control: ServiceControl = .loginItem,
                           environment: [String: String] = ProcessInfo.processInfo.environment, relay: String? = nil,
                           say: (String) -> Void) throws -> Outcome {
        guard install.isInstalled() else { throw Failure.notInstalled(install.root.path) }
        let file = TeamPhones.file(install: install)
        let record = install.data.appendingPathComponent("process.json")
        let status = install.tunnel.appendingPathComponent("status.json")
        let pid = ProcessFiles.pid(in:), alive = ProcessFiles.alive, jsonObject = ProcessFiles.jsonObject(at:)
        let running = pid(record).flatMap { alive($0) ? $0 : nil }
        let job = control.job()
        if let job, job != running { throw Failure.otherInstall(job: job) }
        if job == nil, let running { throw Failure.outsideLoginItem(running: running) }
        // The running service serves the setting already: a restart would only stop the turns of the agents. With the
        // phones on, that needs the relay route and a live sidecar of this data folder (its tunnel/status.json), as below.
        if on {
            // The route of the phones comes from a relay. The check comes before each answer, also "already on".
            do {
                try PreviewRequest.checkRelay(install: install, relay: relay)
            } catch {
                throw Failure.previewRelay((error as? TeamFailure)?.lines.first ?? PreviewRequest.relayRefusal)
            }
        }
        let served = jsonObject(record)?["phones"] as? Bool == on && FileManager.default.fileExists(atPath: file.path) == on
        if job != nil, served, !on || install.hasRelayRoute() && pid(status).map(alive) == true {
            say("The phones of the members are already \(on ? "on" : "off"). Coconuts did not start the service again.")
            return .already
        }
        if on {
            var environment = PreviewRequest.environment(LoginEnvironment.make(base: environment, loginPath: nil),
                                                         base: environment, install: install)
            guard let python = PythonLocator(environment: environment).locate() else { throw Failure.noPython }
            // tunnel.py uses the sidecar of this bundle, as in an update (Launch.update), and compiles no sidecar. It can
            // still build another helper, such as the helper of the notifications.
            environment["COCONUT_SIDECAR"] = helpers.appendingPathComponent("tunnel-sidecar").path
            let script = install.root.appendingPathComponent("scripts/tunnel.py").path
            let arguments = [script, "route", "--data-dir", install.data.path] + (relay.map { ["--relay", $0] } ?? [])
            guard ProcessFiles.wait(python, arguments, environment: environment) == 0 else { throw Failure.noRoute }
            guard FileManager.default.createFile(atPath: file.path, contents: Data(),
                                                 attributes: [.posixPermissions: 0o600]) else {
                throw Failure.noWrite(file.path)
            }
        } else if FileManager.default.fileExists(atPath: file.path) {
            do {
                try FileManager.default.removeItem(at: file)
            } catch {
                throw Failure.noRemove(file.path, error.localizedDescription)
            }
        }
        say("The phones of the members are \(on ? "on" : "off").")
        guard let job else {
            say("The service does not run now. It reads the setting when it starts.")
            return .notRunning
        }
        guard drain(install: install, record: record, say: say) else { throw Failure.turnsRunning }
        let oldSidecar = pid(status).flatMap { alive($0) ? $0 : nil }
        let started = Date()
        guard control.restart() else { throw Failure.noRestart(job: job) }
        let logs = install.logs.path
        var problem = "The service did not start again in 30 seconds. Look in \(logs)/error.log."
        for _ in 0..<30 {
            sleep(1)
            guard let now = control.job(), now != job, pid(record) == now,
                  let served = jsonObject(record)?["phones"] as? Bool else { continue }
            guard served == on else {
                problem = "The service started again, but it \(on ? "does not serve" : "still serves") the phones."
                continue
            }
            if on {
                let state = jsonObject(status)
                guard let sidecar = pid(status), sidecar != oldSidecar, alive(sidecar),
                      let updated = (state?["updated"] as? String).flatMap({ ISO8601DateFormatter().date(from: $0) }),
                      updated >= started.addingTimeInterval(-1) else {
                    problem = "The service started again, but its relay sidecar does not run. Look in \(logs)/service.log "
                        + "and \(logs)/tunnel-error.log."
                    continue
                }
                say("Coconuts started the service again. Its relay sidecar runs (\(state?["state"] as? String ?? "starting")).")
                say("Pair the phone of a member with coconuts member pair <code> <member> [<company>].")
            } else {
                if let oldSidecar, alive(oldSidecar) {
                    problem = "The service started again, but the relay sidecar \(oldSidecar) still runs."
                    continue
                }
                say("Coconuts started the service again. It serves no phone, and no relay sidecar runs.")
            }
            return .restarted
        }
        throw Failure.notServed(problem)
    }

    /// Before a restart, ask the service to let its running turns end, as an update does (scripts/host.py
    /// drain_for_update), and wait until it says that none runs, at most `seconds`. Return whether it said so. A service
    /// that does not say `drain` restarts at once, so it gives true. The request ends by itself, so a command that stops
    /// early never leaves the service paused, and a drain that does not end takes its request back at once.
    static func drain(install: Install, record: URL, seconds: Int = 600, say: (String) -> Void) -> Bool {
        guard ProcessFiles.jsonObject(at: record)?["drain"] as? Bool == true else { return true }
        let request = install.data.appendingPathComponent("drain-request")
        let drained = install.data.appendingPathComponent("drained")
        try? FileManager.default.removeItem(at: drained)
        let until = Date().timeIntervalSince1970 + Double(seconds + 60)
        guard (try? Data(String(until).utf8).write(to: request, options: .atomic)) != nil else { return false }
        say("Coconuts waits until the running turns of the agents end.")
        var waited = 0
        while waited < seconds, !FileManager.default.fileExists(atPath: drained.path) {
            sleep(1)
            waited += 1
        }
        if FileManager.default.fileExists(atPath: drained.path) { return true }
        try? FileManager.default.removeItem(at: request)
        return false
    }

    /// A member of a space who has a phone, and the count of the paired phones (backend/coconut/team_phone_admin.py).
    public struct Member: Equatable, Sendable, Encodable {
        public var member: String
        public var name: String
        public var room: String
        public var phones: Int

        public init(member: String, name: String, room: String, phones: Int) {
            self.member = member
            self.name = name
            self.room = room
            self.phones = phones
        }
    }

    /// The phone members of this Mac, oldest first, read from the store. Empty without a store or without a phone.
    public static func members(install: Install) -> [Member] {
        let path = install.data.appendingPathComponent("coconut.sqlite3").path
        guard FileManager.default.fileExists(atPath: path) else { return [] }
        let query = "SELECT p.member || char(9) || p.room || char(9) || "
            + "(SELECT COUNT(*) FROM devices d WHERE d.member = p.member) || char(9) || p.name "
            + "FROM team_phones p ORDER BY p.created_at, p.member"
        // First read-only. A store in WAL mode with no running service does not open read-only, so the second try
        // opens it for writing, without creating a file, as RemoveRequest.refusal does. The query changes no row.
        let answers = [SQLITE_OPEN_READONLY, SQLITE_OPEN_READWRITE].lazy.compactMap { flags -> [String]? in
            guard case .success(let rows) = RemoveRequest.rows(path: path, flags: flags, query: query) else { return nil }
            return rows
        }
        return (answers.first ?? []).compactMap { row in
            let parts = row.split(separator: "\t", maxSplits: 3, omittingEmptySubsequences: false).map(String.init)
            guard parts.count == 4, let phones = Int(parts[2]) else { return nil }
            return Member(member: parts[0], name: parts[3], room: parts[1], phones: phones)
        }
    }
}

// The pairing link

/// A one-time pairing link for a phone (`coconuts member invite`, scripts/pairing.py `link`): the camera of the phone reads
/// its QR code and opens Coconuts, which pairs.
public struct PairLink: Equatable, Sendable {
    public let link: String
    public let secret: String
    /// Unix seconds. The link works once, until then.
    public let expires: Double

    public enum Failure: Error, Equatable {
        /// Python did not start.
        case start(String)
        /// The backend refused the member, or gave no setup. The text is its last line, when `make` kept the errors.
        case refused(String?)
    }

    /// Run `Launch.pairingSetup(link: true)` and read the link. Without `keepErrors`, the error text of Python goes to
    /// the terminal, as `coconuts member invite` shows it.
    public static func make(launch: Launch, keepErrors: Bool = false) throws -> PairLink {
        let process = Process()
        process.executableURL = launch.executable
        process.arguments = Array(launch.arguments.dropFirst())
        process.environment = launch.environment
        process.currentDirectoryURL = launch.directory
        let output = Pipe(), errors = Pipe()
        process.standardOutput = output
        if keepErrors { process.standardError = errors }
        do {
            try process.run()
        } catch {
            throw Failure.start(error.localizedDescription)
        }
        let answer = output.fileHandleForReading.readDataToEndOfFile()
        let said = keepErrors ? String(decoding: errors.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self) : ""
        process.waitUntilExit()
        guard process.terminationStatus == 0,
              let fields = try? JSONSerialization.jsonObject(with: answer) as? [String: Any],
              let link = fields["link"] as? String,
              let setup = fields["setup"] as? [String: Any],
              let expires = setup["expires"] as? Double,
              let secret = setup["secret"] as? String else {
            throw Failure.refused(said.split(whereSeparator: \.isNewline).last.map(String.init))
        }
        return PairLink(link: link, secret: secret, expires: expires)
    }

    public var code: PairingQR? { PairingQR(link) }

    /// Write a PNG of the code for a chat or a page that shows pictures, and return its path. Only this user reads it:
    /// the link in it pairs a phone.
    public func savePNG(_ code: PairingQR?) -> String? {
        guard let data = code?.png() else { return nil }
        let file = FileManager.default.temporaryDirectory.appendingPathComponent("coconut-pair-\(Int(expires)).png")
        guard FileManager.default.createFile(atPath: file.path, contents: data, attributes: [.posixPermissions: 0o600]) else {
            return nil
        }
        return file.path
    }

    /// The service refuses the secret after the expiry, so a few seconds more cover a pairing that started just before.
    public func isOver(now: Date = Date()) -> Bool { now.timeIntervalSince1970 >= expires + 5 }

    /// True when the phone that got this link paired.
    public func isUsed(install: Install) -> Bool { pairingSecretUsed(install: install, secret: secret) == true }

    /// The words of `coconuts member invite` for the phone of the person at this Mac: a new phone member with the name of
    /// the person, in the space. After the first phone, a phone member with this name exists: then its member ID
    /// pairs one more phone (backend/coconut/team_phones.py, phone_pairing).
    public static func memberWords(name: String, room: String, phoneMembers: [TeamPhones.Member]) -> [String] {
        if let known = phoneMembers.first(where: { $0.room == room && $0.name.caseInsensitiveCompare(name) == .orderedSame }) {
            return [known.member]
        }
        return [name, room]
    }
}

// The space

extension TeamTool {
    /// `coconuts company create <name>`: make a company. This Mac is its admin. It replaces `python3 scripts/team.py create`
    /// for a person and an agent. `relay` is a relay on this Mac, for a test or a preview.
    func create(name: String, memberName: String?, relay: String?, local: Bool = false, json: Bool = false) async throws -> TeamOutput {
        let data = try await makeSpaceAnswer(name: name, memberName: memberName, relay: relay, local: local)
        let room = try JSONDecoder.team.decode(Answer.self, from: data).room
        if json { return TeamOutput(lines: [try AgentTool.text(data)]) }
        return TeamOutput(lines: ["This Mac made \(room.name).", "ID: \(room.room)",
                                  "To add an agent, run: coconuts agent new <name> --home <agent folder>"])
    }

    func makeSpace(name: String, memberName: String?, relay: String?) async throws -> TeamRoom {
        try JSONDecoder.team.decode(Answer.self,
                                    from: try await makeSpaceAnswer(name: name, memberName: memberName, relay: relay)).room
    }

    /// The answer of the service to `POST /v1/team/rooms`: `{"room": <the space>}`.
    func makeSpaceAnswer(name: String, memberName: String?, relay: String?, local: Bool = false) async throws -> Data {
        if !local, try decode(try await call("GET", "/v1/team/rooms")).helper == false { throw TeamFailure.noHelper }
        var body: [String: Any] = ["name": name]
        if let memberName { body["member_name"] = memberName }
        if let relay { body["relay"] = relay }
        if local { body["local"] = true }
        return try await call("POST", "/v1/team/rooms", body)
    }
}

/// The company of a person at this Mac, with its agent: `coconuts setup company`, and the second step of the setup window.
public enum SpaceSetup {
    public struct Names: Equatable, Sendable {
        /// The name of the person, as the member list shows it.
        public var you: String
        public var space: String
        public var agent: String
        /// The folder of the agent: a full path.
        public var folder: String
        /// Only from `suggested`: the names that it gave before 2026-12-13, when the word was space.
        public var earlier: Earlier?

        /// The name and the folder that `suggested` gives now, and those that it gave before 2026-12-13
        /// ("<first name>'s space"). While `space` and `folder` are still the suggested ones, a run uses again the
        /// company that this Mac made under the earlier name, with its folder (SpaceSetup.run): a second run after an
        /// update makes no second company.
        public struct Earlier: Equatable, Sendable {
            public var suggested: String
            public var suggestedFolder: String
            public var space: String
            public var folder: String
        }

        public init(you: String, space: String, agent: String, folder: String) {
            self.you = you
            self.space = space
            self.agent = agent
            self.folder = folder
        }

        /// What the form shows first: the name of the account, "<first name>'s company", the agent "Coconut", and a
        /// folder for the company in `~/coconuts`.
        public static func suggested(fullName: String, home: URL = Install.homeFolder()) -> Names {
            let you = fullName.trimmingCharacters(in: .whitespacesAndNewlines)
            let first = you.split(separator: " ").first.map(String.init) ?? ""
            let space = first.isEmpty ? "My company" : "\(first)\u{2019}s company"
            let before = first.isEmpty ? "My space" : "\(first)\u{2019}s space"
            var names = Names(you: you, space: space, agent: "Coconut", folder: folder(space: space, home: home))
            names.earlier = Earlier(suggested: space, suggestedFolder: names.folder, space: before,
                                    folder: folder(space: before, home: home))
            return names
        }

        /// `~/coconuts/<company>`, in lower case with a hyphen for each run of other characters, as a folder that a
        /// person types in a terminal: "Ada's company" is `~/coconuts/ada-s-company`. Until 2026-12-13 the folder was
        /// `~/Coconut Spaces/<the name as written>`: a Mac that has that folder for this company keeps it, so a second
        /// run finds the agent where it is and makes no second folder.
        public static func folder(space: String, home: URL = Install.homeFolder()) -> String {
            let name = space.trimmingCharacters(in: .whitespacesAndNewlines)
            let written = name.replacingOccurrences(of: "/", with: "-").replacingOccurrences(of: ":", with: "-")
            let before = home.appendingPathComponent("Coconut Spaces", isDirectory: true)
                .appendingPathComponent(written.isEmpty || written.hasPrefix(".") ? "Space" : written, isDirectory: true)
            var isFolder: ObjCBool = false
            if FileManager.default.fileExists(atPath: before.path, isDirectory: &isFolder), isFolder.boolValue {
                return before.path
            }
            return home.appendingPathComponent("coconuts", isDirectory: true)
                .appendingPathComponent(slug(name), isDirectory: true).path
        }

        /// The name in lower case, each run of characters that are no letter and no digit as one hyphen, none at an
        /// end. A name with no letter and no digit is "company".
        public static func slug(_ name: String) -> String {
            let parts = name.lowercased().unicodeScalars
                .split(whereSeparator: { !CharacterSet.alphanumerics.contains($0) })
                .map { String(String.UnicodeScalarView($0)) }
            return parts.isEmpty ? "company" : parts.joined(separator: "-")
        }

        /// The line of the first field that is not filled in, or nil.
        public var problem: String? {
            if you.trimmingCharacters(in: .whitespaces).isEmpty { return "Give your name." }
            if space.trimmingCharacters(in: .whitespaces).isEmpty { return "Give the name of the company." }
            if agent.trimmingCharacters(in: .whitespaces).isEmpty { return "Give the name of the agent." }
            if !(folder as NSString).expandingTildeInPath.hasPrefix("/") { return "Give the full path of the folder of the agent." }
            return nil
        }
    }

    public enum Step: String, CaseIterable, Sendable {
        case space, agent, add, chat
    }

    public struct Result: Equatable, Sendable {
        public var space: String
        public var room: String
        public var agent: String
        public var folder: String
        /// The steps that this run did. A step that found its thing already is not in it.
        public var made: [Step]
        /// True when the chat of the agent is on now.
        public var chat = true

        /// The lines of `coconuts setup company`: one for each step, with "already" for a step that had nothing to do.
        public var lines: [String] {
            func line(_ step: Step, _ new: String, _ old: String) -> String { made.contains(step) ? new : old }
            return [
                line(.space, "This Mac made \(space).", "\(space) is already on this Mac."),
                line(.agent, "This Mac declared the agent \(agent) for the folder \(folder).",
                     "The agent \(agent) is already declared for the folder \(folder)."),
                line(.add, "The agent \(agent) is in \(space) now.",
                     "The agent \(agent) is already in \(space)."),
                made.contains(.chat) ? "The chat of \(agent) is connected."
                    : chat ? "The chat of \(agent) is already connected."
                    : "The chat of \(agent) is off, and this command left it off. To turn it on, run: coconuts agent "
                        + "connect-chat \(TeamTool.shellWord(agent)) --confirm",
            ]
        }
    }

    /// Turn the chat of an agent of this Mac on, as `coconuts agent connect-chat <agent> --confirm` does: it runs
    /// scripts/team_chat.py, which holds the lock of the agent and refuses the data folder of an old full install.
    /// A failure is a TeamFailure with the last line of the script.
    public static func connectChat(agent: String, install: Install, python: URL, environment: [String: String]) throws {
        let launch = Launch.teamChat(install: install, python: python, environment: environment,
                                     arguments: ["connect", agent, "--confirm", "--data-dir", install.data.path])
        let process = Process()
        process.executableURL = launch.executable
        process.arguments = Array(launch.arguments.dropFirst())
        process.environment = launch.environment
        process.currentDirectoryURL = launch.directory
        let errors = Pipe()
        process.standardInput = FileHandle.nullDevice
        process.standardOutput = FileHandle.nullDevice
        process.standardError = errors
        do { try process.run() } catch { throw TeamFailure("Coconuts could not start Python.") }
        let text = String(decoding: errors.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self)
        process.waitUntilExit()
        guard process.terminationStatus == 0 else {
            let line = text.split(separator: "\n").last.map(String.init)
            throw TeamFailure(line ?? "Coconuts could not turn the chat on. Try again.")
        }
    }

    /// Make the space, declare the agent for its folder, add the agent to the space, and connect its chat. A second
    /// run after a failure is safe, and a run never takes a thing that the person did not make here:
    /// - the space: only an active space with exactly this name of which this Mac is the admin is used again. Else the
    ///   run makes a new space, also on a Mac that is a member of the space of another person;
    /// - the agent: only the agent of this folder is used again. An agent with this name for another folder stops the
    ///   run before it changes anything;
    /// - the chat: the same change as `coconuts agent connect-chat <agent> --confirm` (scripts/team_chat.py), only for
    ///   an agent that this run declared. An agent that was there keeps its chat as it is.
    /// `progress` gets each step before it starts. A failure is a TeamFailure with the text of the service.
    /// A caller with a preview folder checks the relay first (PreviewRequest.checkRelay).
    public static func run(_ names: Names, transport: TeamTransport, relay: String? = nil,
                           fileManager: FileManager = .default,
                           progress: @Sendable (Step) -> Void = { _ in }) async throws -> Result {
        if let problem = names.problem { throw TeamFailure(lines: [problem], status: 64) }
        let tool = TeamTool(transport: transport)
        let you = names.you.trimmingCharacters(in: .whitespaces), agentName = names.agent.trimmingCharacters(in: .whitespaces)
        var spaceName = names.space.trimmingCharacters(in: .whitespaces)
        var folderPath = names.folder
        func own(_ name: String) -> (TeamRoom) -> Bool { { $0.name == name && $0.isAdmin && $0.state == "active" } }
        // Each check comes before the first change.
        let rooms = try tool.decode(try await tool.call("GET", "/v1/team/rooms")).rooms
        // The suggested name was "<first name>'s space" before 2026-12-13. A run with the suggested names of today
        // goes on with the company that this Mac made under that name, in its folder, and makes no second one.
        if let earlier = names.earlier, names.space == earlier.suggested, names.folder == earlier.suggestedFolder,
           !rooms.contains(where: own(spaceName)), rooms.contains(where: own(earlier.space)) {
            spaceName = earlier.space
            folderPath = earlier.folder
        }
        let folder = URL(fileURLWithPath: (folderPath as NSString).expandingTildeInPath).standardizedFileURL
        var made: [Step] = []

        func bots() async throws -> [TeamServiceStatus.Bots.Bot] {
            try JSONDecoder.team.decode(TeamServiceStatus.Bots.self, from: try await tool.call("GET", "/v1/team/bots")).bots
        }
        // The service keeps the real path of a folder.
        let real = folder.resolvingSymlinksInPath().path
        func ours(_ bot: TeamServiceStatus.Bots.Bot) -> Bool { bot.home == real || bot.home == folder.path }
        var listed = try await bots()
        if let other = listed.first(where: { !ours($0) && $0.name.caseInsensitiveCompare(agentName) == .orderedSame }) {
            throw TeamFailure("This Mac already has an agent with the name \(other.name), for the folder "
                              + "\(other.home ?? "of another agent"). Give the agent another name, or use that folder. "
                              + "Nothing changed.")
        }

        progress(.space)
        var room: TeamRoom
        if let found = rooms.first(where: own(spaceName)) {
            room = found
        } else {
            room = try await tool.makeSpace(name: spaceName, memberName: you, relay: relay)
            made.append(.space)
        }

        progress(.agent)
        var bot = listed.first(where: ours)
        if bot == nil {
            do {
                try fileManager.createDirectory(at: folder, withIntermediateDirectories: true)
            } catch {
                throw TeamFailure("Coconuts could not make the folder \(folder.path): \(error.localizedDescription)")
            }
            _ = try await tool.call("POST", "/v1/team/bots", ["name": agentName, "home": folder.path])
            made.append(.agent)
            listed = try await bots()
            bot = listed.first(where: ours)
        }
        guard let bot, let id = bot.id else {
            throw TeamFailure("The service answered, but this Mac has no agent \(agentName). Try again.")
        }

        progress(.add)
        if !room.bots.contains(where: { $0.thisMac && $0.botId == id }) {
            _ = try await tool.call("POST", "/v1/team/rooms/\(tool.path(room.room))/bots", ["bot_id": id])
            guard try await tool.shares(.init(id: id, name: bot.name), in: room) else {
                throw TeamFailure("The service answered, but the agent \(bot.name) is not in \(room.name). Try again.")
            }
            made.append(.add)
        }

        progress(.chat)
        // Only an agent that this run declared gets its chat. A person turned the chat of an earlier agent off.
        if made.contains(.agent), bot.chat != true {
            _ = try await tool.call("PATCH", "/v1/team/bots/\(tool.path(id))", ["chat": true])
            made.append(.chat)
        }
        room.name = room.name.isEmpty ? spaceName : room.name
        return Result(space: room.name, room: room.room, agent: bot.name, folder: bot.home ?? folder.path, made: made,
                      chat: bot.chat == true || made.contains(.chat))
    }
}

// Claude Code

/// Whether the `claude` command of Claude Code is on this Mac. Coconuts only looks: it runs nothing and installs nothing.
public enum ClaudeCode {
    /// The places to look, in order: each folder of the PATH of the login shell, then the places where its installers
    /// put the command.
    public static func candidates(loginPath: String?, home: URL = Install.homeFolder()) -> [URL] {
        let folders = (loginPath ?? "").split(separator: ":").map(String.init).filter { $0.hasPrefix("/") }
        return folders.map { URL(fileURLWithPath: $0).appendingPathComponent("claude") } + [
            home.appendingPathComponent(".local/bin/claude"),
            URL(fileURLWithPath: "/opt/homebrew/bin/claude"), URL(fileURLWithPath: "/usr/local/bin/claude"),
        ]
    }

    /// The first place that holds a program, or nil.
    public static func locate(loginPath: String?, home: URL = Install.homeFolder(),
                              fileManager: FileManager = .default) -> URL? {
        candidates(loginPath: loginPath, home: home).first { fileManager.isExecutableFile(atPath: $0.path) }
    }

    public static let found = "Claude Code is on this Mac"
    public static let missing = "Claude Code is not on this Mac yet"
}

// The state of the set-up

/// Where the set-up of this Mac stands: what `coconuts setup` prints and what the setup window shows. Nothing stores
/// it: each read looks at the install, the service and the store.
public struct SetupStatus: Equatable, Sendable, Encodable {
    public enum Step: String, Sendable, Encodable {
        case install, space, phone, done
        /// This Mac is on its way into a space: the join did not end yet.
        case joining
        /// The service did not answer, so nobody knows the step.
        case unknown
    }

    /// The path of the Python that runs Coconuts, or nil when the Mac has none.
    public var python: String?
    public var install: String
    public var installed: Bool
    public var service: Status.Service
    public var space: String?
    public var room: String?
    /// The member ID of this Mac in the space, and the name of that member.
    public var member: String?
    public var memberName: String?
    public var agent: String?
    public var agentID: String?
    /// How many agents the space has, on each Mac. A space of this Mac with none is a set-up that stopped.
    public var spaceAgents = 0
    /// An agent of the space that runs on another Mac, and the member whose Mac it is. Only without an agent here.
    public var otherAgent: String?
    public var otherAgentMember: String?
    public var agentFolder: String?
    public var chat: Bool
    /// The state of the space: active, or joining while this Mac waits for its join.
    public var spaceState: String?
    /// True while the agent runner of the agent takes its messages.
    public var agentRunner = false
    /// True when this Mac is the admin of the space.
    public var admin = false
    /// Why the space and the agent are not known: the service did not answer. Nil after a full read.
    public var unread: String?
    public var phonesOn: Bool
    public var phoneMembers: [TeamPhones.Member]
    public var claudeCode: String?
    /// True when an adapter outside Coconuts answers for the agent, and the runner of Coconuts does not.
    public var outsideAdapter = false
    /// The chosen harness of the runner, or nil when nobody read it (no Python, or an older backend).
    public var runner: RunnerFacts?
    /// The skills of the install, with the state of each copy in the agent folder. Empty without an agent folder.
    public var skills: [Skills.Item] = []
    public var github = GitHubFacts()
    /// The guide that finishes the set-up, when the install has it.
    public var guide: String?

    /// The four parts of the end of the set-up (SetupFinish.swift), as the guide does them and the window shows them.
    /// With an outside adapter, the folder and the model are the business of that program: both are done, and the
    /// set-up changes neither.
    public var folderReady: Bool { agentFolder != nil && (outsideAdapter || runner?.personaThere == true) }
    public var skillsReady: Bool { !skills.isEmpty && !skills.contains { $0.state == "missing" } }
    public var modelReady: Bool { agent != nil && (outsideAdapter || runner?.canAnswer == true) }
    /// What answers: "outside" (a program of the person), "key" (the harness with its key), "login" (a harness with
    /// its own login), or nil.
    public var modelBy: String? {
        guard modelReady else { return nil }
        return outsideAdapter ? "outside" : runner?.takesKey == true ? "key" : "login"
    }
    public var finished: Bool { folderReady && skillsReady && modelReady && github.ready }
    /// True when something on this Mac answers a chat of the agent: an outside adapter, or the runner with a harness
    /// that can answer. A runner that nobody could read counts as before: connected is enough.
    public var answers: Bool { agentRunner && (outsideAdapter || runner?.canAnswer ?? true) }

    public init(python: String?, install: String, installed: Bool, service: Status.Service, space: String? = nil,
                room: String? = nil, member: String? = nil, memberName: String? = nil, agent: String? = nil,
                agentFolder: String? = nil, chat: Bool, phonesOn: Bool, phoneMembers: [TeamPhones.Member],
                claudeCode: String?) {
        self.python = python
        self.install = install
        self.installed = installed
        self.service = service
        self.space = space
        self.room = room
        self.member = member
        self.memberName = memberName
        self.agent = agent
        self.agentFolder = agentFolder
        self.chat = chat
        self.phonesOn = phonesOn
        self.phoneMembers = phoneMembers
        self.claudeCode = claudeCode
    }

    public var pairedPhones: Int { phoneMembers.reduce(0) { $0 + $1.phones } }

    /// The first step that is not complete. Only an active space counts. A Mac in a space without an agent of its
    /// own is complete, when another Mac runs the agent of the space or when the space is of another person: its own
    /// space is a choice (`coconuts setup company`), not a missing step. Only a space of which this Mac is the admin,
    /// with no agent at all, is a set-up that stopped. A chat that is off is a choice too, and it is no step.
    public var step: Step {
        if !installed || service == .notInstalled || service == .stopped { return .install }
        if unread != nil { return .unknown }
        if space == nil { return .space }
        if spaceState == "joining" { return .joining }
        guard agent != nil else { return admin && spaceAgents == 0 ? .space : .done }
        if pairedPhones == 0 { return .phone }
        return .done
    }

    /// The word of `coconuts setup` for the step: install, company, joining, phone, none after the set-up, or unknown.
    /// `--json` keeps the word of before for the company: `next_step` is `space`.
    public var nextStep: String { step == .done ? "none" : step == .space ? "company" : step.rawValue }

    enum CodingKeys: String, CodingKey {
        case python, install, installed, service, space, room, member, agent, chat
        case memberName = "member_name", agentFolder = "agent_folder", phonesOn = "phones_on"
        case phoneMembers = "phone_members", claudeCode = "claude_code", pairedPhones = "paired_phones"
        case step = "next_step", agentRunner = "agent_runner", admin, unread, spaceState = "space_state"
        case agentID = "agent_id", spaceAgents = "space_agents", otherAgent = "other_agent"
        case otherAgentMember = "other_agent_member"
        case harness, key, persona, skills, github, guide, answers, finish
        case outside, modelBy = "model_by", harnessInstalled = "harness_installed", signedIn = "signed_in"
    }

    public func encode(to encoder: Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(python, forKey: .python)
        try container.encode(install, forKey: .install)
        try container.encode(installed, forKey: .installed)
        try container.encode(service, forKey: .service)
        try container.encode(space, forKey: .space)
        try container.encode(room, forKey: .room)
        try container.encode(member, forKey: .member)
        try container.encode(memberName, forKey: .memberName)
        try container.encode(agent, forKey: .agent)
        try container.encode(agentID, forKey: .agentID)
        try container.encode(spaceAgents, forKey: .spaceAgents)
        try container.encode(otherAgent, forKey: .otherAgent)
        try container.encode(otherAgentMember, forKey: .otherAgentMember)
        try container.encode(spaceState, forKey: .spaceState)
        try container.encode(agentFolder, forKey: .agentFolder)
        try container.encode(chat, forKey: .chat)
        try container.encode(agentRunner, forKey: .agentRunner)
        try container.encode(admin, forKey: .admin)
        try container.encode(unread, forKey: .unread)
        try container.encode(phonesOn, forKey: .phonesOn)
        try container.encode(phoneMembers, forKey: .phoneMembers)
        try container.encode(claudeCode, forKey: .claudeCode)
        try container.encode(pairedPhones, forKey: .pairedPhones)
        try container.encode(nextStep, forKey: .step)
        // The end of the set-up. `key` says only whether the harness has the key that it takes: true, false, or null
        // for a harness that takes none. No field holds a key.
        try container.encode(runner?.harness, forKey: .harness)
        try container.encode(runner?.takesKey == true ? runner?.key : nil, forKey: .key)
        try container.encode(runner?.persona, forKey: .persona)
        try container.encode(skills, forKey: .skills)
        try container.encode(github, forKey: .github)
        try container.encode(guide, forKey: .guide)
        try container.encode(answers, forKey: .answers)
        try container.encode(runner?.installed, forKey: .harnessInstalled)
        try container.encode(runner?.signedIn, forKey: .signedIn)
        // True when a program of the person answers for the agent. Then the set-up leaves the folder and the model.
        try container.encode(outsideAdapter, forKey: .outside)
        try container.encode(modelBy, forKey: .modelBy)
        // `github` is null when nobody asked gh (`coconuts setup --json --github` asks).
        try container.encode(["agent_folder": folderReady, "skills": skillsReady, "model": modelReady,
                              "github": github.asked ? github.ready : nil] as [String: Bool?], forKey: .finish)
    }

    /// Read the state. `python`, `claudeCode` and `github` (the `gh` command and its account) come from the caller,
    /// because finding them runs a program. `environment` is for the one program that this read runs: the runner, which
    /// says its harness from files.
    public static func read(install: Install, python: URL?, claudeCode: URL?, github: GitHubFacts = GitHubFacts(),
                            environment: [String: String] = ProcessInfo.processInfo.environment) async -> SetupStatus {
        let healthy = await StatusReader.checkHealth(url: StatusReader.healthURL(install: install))
        let service = StatusReader(install: install).read(healthy: healthy).service
        var status = SetupStatus(python: python?.path, install: install.root.path, installed: install.isInstalled(),
                                 service: service, chat: false, phonesOn: TeamPhones.isOn(install: install),
                                 phoneMembers: TeamPhones.members(install: install), claudeCode: claudeCode?.path)
        status.github = github
        let guide = SetupGuide.file(install: install)
        status.guide = FileManager.default.isReadableFile(atPath: guide.path) ? guide.path : nil
        if service == .starting {
            status.unread = "The service runs, but it does not answer yet."
        }
        guard service == .running else { return status }
        let tool = TeamTool(transport: BridgeTransport(install: install, timeout: BridgeTransport.listTimeout))
        let rooms: [TeamRoom], bots: [TeamServiceStatus.Bots.Bot]
        do {
            rooms = try tool.decode(try await tool.call("GET", "/v1/team/rooms")).rooms
            bots = try JSONDecoder.team.decode(TeamServiceStatus.Bots.self,
                                               from: try await tool.call("GET", "/v1/team/bots")).bots
        } catch {
            // A read that failed is not a Mac without a space.
            status.unread = (error as? TeamFailure)?.lines.first ?? "The service gave an answer that this tool cannot read."
            return status
        }
        // Only an active space counts: the one with an agent of this Mac, else the one of which this Mac is the admin,
        // else the first. A space that is removed or gone is no space. Without an active one, a join that runs shows.
        let active = rooms.filter { $0.state == "active" }
        let room = active.first { $0.bots.contains(where: \.thisMac) } ?? active.first(where: \.isAdmin) ?? active.first
            ?? rooms.first { $0.state == "joining" }
        status.space = room?.name
        status.spaceState = room?.state
        status.room = room?.room
        status.member = room?.member
        status.admin = room?.isAdmin ?? false
        status.memberName = room?.members.first(where: \.thisMac)?.name
        let shared = room?.bots.first(where: \.thisMac)
        if let bot = bots.first(where: { $0.id != nil && $0.id == shared?.botId }) {
            status.agent = bot.name
            status.agentID = bot.id
            status.agentFolder = bot.home
            status.chat = bot.chat ?? false
            status.agentRunner = bot.adapter ?? false
            status.outsideAdapter = bot.outside ?? false
        } else if room?.isAdmin == true, let other = room?.bots.first(where: { !$0.thisMac }) {
            status.otherAgent = other.name
            status.otherAgentMember = other.memberName
        }
        status.spaceAgents = room?.bots.count ?? 0
        // Only the phones of this space count.
        status.phoneMembers = status.phoneMembers.filter { room == nil || $0.room == room?.room }
        if let python {
            status.runner = RunnerFacts.read(install: install, python: python, home: status.agentFolder,
                                             environment: environment)
        }
        // The record of the runner counts too: it is what `agent use` would empty.
        if let folder = status.agentFolder, let outside = status.runner?.outside {
            let real = URL(fileURLWithPath: folder).resolvingSymlinksInPath().path
            if outside.contains(folder) || outside.contains(real) { status.outsideAdapter = true }
        }
        if let folder = status.agentFolder.map({ URL(fileURLWithPath: $0, isDirectory: true) }) {
            status.skills = Skills.list(install: install, folder: folder)
            status.github.repository = GitHubFacts.repository(folder: folder)
        }
        return status
    }

    /// The lines of `coconuts setup`: one fact on each line, and a line that needs an action says what to run. `app` is
    /// the path of Coconut.app.
    public func lines(app: String) -> [String] {
        let word = TeamTool.shellWord
        let noAgent = otherAgent != nil ? "The agent runs on another Mac." : "This Mac has no agent."
        // Each line has its own type, so the compiler checks one small expression at a time: one array of them all
        // was more than the Swift of an older image could type-check.
        let pythonLine: String = python.map { "Python: \($0)" } ?? "Python: not found. \(PythonLocator.missingLine)"
        let installLine: String = installed ? "Coconuts: installed in \(install)"
            : "Coconuts: not installed. Run: open -g \(word(app)) --args \(SetUpRequest.argument)"
        let serviceLine: String = "Service: " + service.rawValue.replacingOccurrences(of: "_", with: " ")
        let companyLine: String
        if unread != nil {
            companyLine = "Company: unknown"
        } else if let space {
            companyLine = spaceState == "joining"
                ? "Company: \(space). This Mac is joining it. Run coconuts setup again in a minute."
                : "Company: \(space)"
        } else {
            companyLine = "Company: none. Run: coconuts setup company"
        }
        let agentLine: String
        if unread != nil {
            agentLine = "Agent: unknown"
        } else if let agent {
            agentLine = "Agent: \(agent) (\(agentFolder ?? "no folder"))"
        } else if space == nil {
            agentLine = "Agent: none. Run: coconuts setup company"
        } else if spaceState == "joining" {
            agentLine = "Agent: none"
        } else if let otherAgent {
            agentLine = "Agent: \(otherAgent), on the Mac of \(otherAgentMember ?? "another member")"
        } else if admin {
            agentLine = "Agent: none. Run: coconuts setup company --company \(word(space ?? ""))"
        } else {
            agentLine = "Agent: none. To make a company of your own with an agent, run: coconuts setup company"
        }
        let chatState: String
        if unread != nil {
            chatState = "unknown"
        } else if agent == nil {
            chatState = "none. \(noAgent)"
        } else {
            chatState = chat ? "on" : "off. Run: coconuts agent connect-chat \(word(agent ?? "")) --confirm"
        }
        let runnerState: String
        if unread != nil {
            runnerState = "unknown"
        } else if agent == nil {
            runnerState = "none. \(noAgent)"
        } else if agentRunner {
            runnerState = answers ? "connected" : "connected, and it cannot answer yet. See the line Model."
        } else if chat {
            runnerState = "not connected. Nothing on this Mac answers a chat of the agent."
        } else {
            runnerState = "not connected, and the chat of the agent is off. Nothing on this Mac answers a chat of the agent."
        }
        let phonesLine: String = "Phones: " + (phonesOn ? "on" : "off. Run: coconuts settings phones on")
        let pairedLine: String = pairedPhones > 0 ? "Paired phones: \(pairedPhones)"
            : "Paired phones: none. Run: coconuts member invite <your name>"
        let claudeLine: String = claudeCode.map { "\(ClaudeCode.found): \($0)" } ?? "\(ClaudeCode.missing)."
        let first: [String] = [pythonLine, installLine, serviceLine, companyLine, agentLine,
                               "Chat of the agent: " + chatState, "Agent runner: " + runnerState, phonesLine,
                               pairedLine, claudeLine]
        let last: [String] = ["Next step: \(nextStep)"]
        return first + finishLines + last
    }

    /// The lines of the end of the set-up, only on a Mac with an agent: the agent folder, the skills, the model and
    /// GitHub.
    var finishLines: [String] {
        guard unread == nil, agent != nil else { return [] }
        let installed = skills.filter { $0.state != "missing" }.count
        let label = runner?.label ?? "the harness"
        return [
            "Agent folder: " + (outsideAdapter ? "a program of your own runs the agent in it. Coconuts writes nothing there."
                : folderReady ? "ready"
                : runner?.persona.map { "\($0) is not in it yet. Run: coconuts agent folder" } ?? "unknown"),
            "Skills: " + (skills.isEmpty ? "unknown" : skillsReady ? "\(installed) of \(skills.count) installed"
                : "\(installed) of \(skills.count) installed. Run: coconuts skills install"),
            "Model: " + (outsideAdapter ? "a program of your own on this Mac answers for the agent. Nothing to set up."
                : runner == nil ? "unknown" : runner?.harness == nil ? "the runner is off. Run: coconuts agent use <harness>"
                : runner?.installed != true ? "\(label) is not on this Mac"
                : runner?.takesKey != true ? (runner?.signedIn == true ? "\(label) answers with its own login"
                    : runner?.signedIn == false ? "\(label) is signed out. \(runner?.signIn ?? "")"
                    : "\(label) did not say whether it is signed in. Run: coconuts agent status")
                : runner?.key == true ? "\(label) has its key"
                : "\(label) has no key. Run: coconuts agent key"),
            "GitHub: " + (!github.asked ? (github.repository.map { "repository \($0). " } ?? "")
                    + "For gh and its account, run: coconuts github status"
                : github.gh == nil ? "gh is not on this Mac. Run: brew install gh"
                : github.login == nil ? "signed out. Run it yourself in Terminal: gh auth login"
                : github.repository.map { "\(github.login ?? ""), repository \($0)" }
                    ?? "\(github.login ?? ""), no repository. Run: coconuts github use <owner>/<name>"),
            guide.map { "Guide: \($0)" } ?? "Guide: none. Run: coconuts update",
        ]
    }
}

/// The words of `coconuts setup`.
public enum SetupCommand: Equatable, Sendable {
    case show(json: Bool, github: Bool = false)
    case space(you: String?, space: String?, agent: String?, folder: String?, relay: String?, json: Bool = false)

    public static let usage = """
        Usage: coconuts setup [--json] [--github]
               coconuts setup company [--you <your name>] [--company <name>] [--agent <name>] [--folder <path>] [--json]
        """

    public static func parse(_ arguments: [String]) throws -> SetupCommand {
        // `setup space`, `--space` and `--team` are the earlier names.
        guard arguments.first == "company" || arguments.first == "space" else {
            guard Set(arguments).isSubset(of: ["--json", "--github"]), Set(arguments).count == arguments.count else {
                throw TeamFailure(lines: [usage], status: 64)
            }
            return .show(json: arguments.contains("--json"), github: arguments.contains("--github"))
        }
        var options: [String: String] = [:]
        var index = 1, json = false
        while index < arguments.count {
            let name = CompanyOption.names.contains(arguments[index]) ? "--space" : arguments[index]
            if name == "--json" && !json {
                json = true
                index += 1
                continue
            }
            guard ["--you", "--space", "--agent", "--folder", "--relay"].contains(name), index + 1 < arguments.count,
                  options[name] == nil else { throw TeamFailure(lines: [usage], status: 64) }
            options[name] = arguments[index + 1]
            index += 2
        }
        return .space(you: options["--you"], space: options["--space"], agent: options["--agent"],
                      folder: options["--folder"], relay: options["--relay"], json: json)
    }
}
