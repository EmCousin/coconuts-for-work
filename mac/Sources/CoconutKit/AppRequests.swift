import Foundation
import SQLite3

/// The environment of the service that an older backend needs for one release. Before 2026-12-07 the backend started
/// the full service without `COCONUT_MODE=team` (server.py). A new app runs the old backend until its install of the
/// new source ends, and after a failed update. The backend of today ignores the variable. Remove it one release later.
public enum OlderBackend {
    public static let environment = ["COCONUT_MODE": "team"]
}

/// `Coconut.app --set-up`: register the login items and install the source that the app carries. An older install
/// script also gives `--team-only`, which changes nothing now.
public enum SetUpRequest {
    public static let argument = "--set-up"

    public static func asked(arguments: [String]) -> Bool { arguments.contains(argument) }

    /// The arguments of `coconuts install-source` that the app runs.
    public static func installSourceArguments(ifNeeded: Bool) -> [String] {
        ifNeeded ? ["install-source", "--if-needed"] : ["install-source"]
    }
}

/// `Coconut.app --remove`: the app removes its login items (no approval needed), runs the uninstaller of its own install
/// folder, moves that folder to the Trash, removes its preferences, and quits. The app reads the argument only when it
/// starts.
public enum RemoveRequest {
    public static let argument = "--remove"

    public static func asked(arguments: [String]) -> Bool { arguments.contains(argument) }

    /// How long a removal waits until launchd unloaded the service job after the unregister, and how long a read of
    /// the store waits while another process holds it.
    public static let unloadSeconds: TimeInterval = 30
    public static let busyMilliseconds: Int32 = 5000
    /// The end of the line of a removal that stopped after the login items went: they come back, and the service runs.
    public static let restored = " Coconuts added its login items again, so the service runs as before."

    /// The line of a removal on the data folder of an old full install, which the previous app refused too.
    public static let fullInstall = "This data folder belongs to an old full Coconuts install, so Coconut.app --remove "
        + "removed nothing. To remove this install, open Uninstall Coconut.command."

    /// The line that stops a removal before it changes anything, or nil.
    /// - A store without the mark of the one service (service_base.MODE_MARK, the table `service_mode`) belongs to an old
    ///   full install: the one service writes the mark at its first start.
    /// - A bot whose record has `chat` or `plugin` has (or may have) the team chat of Coconuts in its agent folder, and
    ///   only `coconuts agent disconnect-chat` takes that away (scripts/team_chat.py).
    /// The question works also when the service is down. A store that does not read gives a refusal too: the removal
    /// cannot know.
    public static func refusal(install: Install) -> String? {
        let path = install.data.appendingPathComponent("coconut.sqlite3").path
        guard FileManager.default.fileExists(atPath: path) else { return nil }
        let unknown = "Coconuts could not read its store, so it removed nothing. Run coconuts status, then try again."
        // First read-only, with a wait while the service holds the store, for example while it starts. A store in
        // WAL mode whose last writer was killed needs a recovery, which a read-only connection cannot run: the second
        // try opens it for writing, without creating a file. The recovery changes no row, and the removal deletes the
        // store after this question anyway.
        for flags in [SQLITE_OPEN_READONLY, SQLITE_OPEN_READWRITE] {
            guard case .success(let marks) = rows(path: path, flags: flags, query: markQuery) else { continue }
            guard !marks.isEmpty else { return fullInstall }
            guard case .success(let names) = rows(path: path, flags: flags, query: chatBotsQuery) else { continue }
            guard !names.isEmpty else { return nil }
            return "The agent folder of \(names.joined(separator: ", ")) has the chat of Coconuts connected. For each agent, "
                + "run coconuts agent disconnect-chat <agent>, then remove Coconuts."
        }
        return unknown
    }

    struct StoreError: Error {}

    static let markQuery = "SELECT mode FROM service_mode WHERE mode = 'team' LIMIT 1"
    static let chatBotsQuery = "SELECT json_extract(data, '$.name') FROM bots WHERE json_extract(data, '$.chat') = 1 "
        + "OR json_extract(data, '$.plugin') = 1 ORDER BY rowid"

    /// The first column of each row of the query, read with these open flags. A store without the table has no row.
    static func rows(path: String, flags: Int32, query: String) -> Result<[String], StoreError> {
        var db: OpaquePointer?
        defer { sqlite3_close(db) }
        guard sqlite3_open_v2(path, &db, flags, nil) == SQLITE_OK else { return .failure(StoreError()) }
        sqlite3_busy_timeout(db, busyMilliseconds)
        var statement: OpaquePointer?
        defer { sqlite3_finalize(statement) }
        guard sqlite3_prepare_v2(db, query, -1, &statement, nil) == SQLITE_OK else {
            let message = sqlite3_errmsg(db).map { String(cString: $0) } ?? ""
            return message.contains("no such table") ? .success([]) : .failure(StoreError())
        }
        var names: [String] = []
        var step = sqlite3_step(statement)
        while step == SQLITE_ROW {
            names.append(sqlite3_column_text(statement, 0).map { String(cString: $0) } ?? "")
            step = sqlite3_step(statement)
        }
        return step == SQLITE_DONE ? .success(names) : .failure(StoreError())
    }

    /// A removal in an order in which a refusal changes nothing that stays changed:
    /// 1. The question of the store (`refusal`): nothing changed yet.
    /// 2. The login items go (`unregister`).
    /// 3. A wait, at most `unloadSeconds`, until launchd unloaded the service job (`unloaded`): the uninstaller
    ///    refuses while it still runs.
    /// 4. The uninstaller removes the data and the folder (`uninstall`).
    /// When step 2 or 3 fails, or the uninstaller fails while the store is still there (it refused, so it removed
    /// nothing), the login items come back (`register`), and the line says so. Each closure returns the line of a
    /// failure, or nil.
    public static func run(install: Install, question: (Install) -> String? = refusal,
                           unregister: () -> String?, unloaded: () -> Bool,
                           uninstall: () -> String?, register: () -> String?,
                           wait: (TimeInterval) -> Void = { Thread.sleep(forTimeInterval: $0) }) -> String? {
        if let line = question(install) { return line }
        func putBack(_ line: String) -> String {
            if let failure = register() { return line + " " + failure }
            return line + restored
        }
        if let failure = unregister() { return putBack(failure) }
        var waited: TimeInterval = 0
        while !unloaded() {
            guard waited < unloadSeconds else {
                return putBack("launchd did not stop the Coconuts service within \(Int(unloadSeconds)) seconds, so "
                               + "Coconuts removed nothing.")
            }
            wait(0.5)
            waited += 0.5
        }
        if let failure = uninstall() {
            let store = install.data.appendingPathComponent("coconut.sqlite3").path
            return FileManager.default.fileExists(atPath: store) ? putBack(failure) : failure
        }
        return nil
    }

    /// True when launchd no longer has the job of the service of this account.
    public static func serviceUnloaded() -> Bool {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/bin/launchctl")
        process.arguments = ["print", "gui/\(getuid())/\(Agent.service.rawValue)"]
        process.standardOutput = FileHandle.nullDevice
        process.standardError = FileHandle.nullDevice
        do {
            try process.run()
        } catch {
            return true
        }
        process.waitUntilExit()
        return process.terminationStatus != 0
    }

    /// The preferences that Coconuts writes for an install, which a removal deletes, so a later set-up starts clean:
    /// Start at Login, the update state of `coconuts status` and `coconuts update`, the automatic update setting of
    /// `coconuts settings`, and `InstallMode`, which an older app wrote. `InstallDirectory` stays: it names a checkout.
    public static let preferenceKeys = [
        "InstallMode", "startAtLogin", UpdatePreferences.resultKey, UpdatePreferences.pendingInstallKey,
        UpdatePreferences.requestKey, UpdatePreferences.automaticChecksKey, UpdatePreferences.automaticInstallKey,
        UpdatePreferences.lastCheckKey,
    ]
}

/// The phones of the members of the spaces of this Mac (backend/coconut/team_phones.py): on while the file
/// `team-phones` is in the data folder. The service reads it when it starts.
public enum TeamPhones {
    public static func file(install: Install) -> URL { install.data.appendingPathComponent("team-phones") }

    public static func isOn(install: Install, fileManager: FileManager = .default) -> Bool {
        fileManager.fileExists(atPath: file(install: install).path)
    }
}
