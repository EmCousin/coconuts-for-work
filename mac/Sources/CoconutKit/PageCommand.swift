import Foundation

/// `coconuts page save|read|delete`: a page of the Library for an agent that Coconuts does not run, for example a mote
/// that a plugin starts. Such an agent has no coconut_save_document tool outside a turn that Coconuts started. The
/// command calls the page routes of the tooling of the Mac with the token of the bridge file, and never prints the
/// token: POST and DELETE /v1/gateway/document (backend/coconut/server.py, PAGE_ROUTE), and POST /v1/gateway/tools
/// without a turn for a read, which the service refuses (TeamTurns.gateway_tool in backend/coconut/team_turns.py
/// answers 409 outside a turn). In each route the agent folder names the agent.
public struct PageRun: Equatable, Sendable {
    public var verb = ""
    public var fields: [String: String] = [:]
    public var file: String?
    public var json = false

    public static let usage = "This is not a form of coconuts page. Run coconuts help page."
    static let options = ["--home": "home", "--key": "key", "--title": "title", "--format": "format",
                          "--summary": "summary", "--audience": "audience", "--file": "file"]
    /// The options that each verb needs, and the other options that it takes.
    static let verbs: [String: (needs: Set<String>, takes: Set<String>)] = [
        "save": (["--home", "--key", "--title", "--audience", "--file"], ["--format", "--summary", "--json"]),
        // The answer of a read is JSON with and without --json.
        "read": (["--home"], ["--key", "--json"]),
        "delete": (["--home", "--key"], ["--json"]),
    ]
    /// MAX_CONTENT of backend/coconut/documents.py: the service refuses a larger page.
    static let maxContent = 512 * 1024

    /// Read the arguments after `page`. An empty value (an unset shell variable) or an option in the place of a value
    /// is refused before any path work: an empty home would name the folder of this shell.
    public static func parse(_ arguments: [String]) throws -> PageRun {
        let refusal = TeamFailure(lines: [usage], status: 64)
        guard let verb = arguments.first, let rule = verbs[verb] else { throw refusal }
        let known = rule.needs.union(rule.takes)
        var run = PageRun(verb: verb), given = Set<String>(), index = 1
        while index < arguments.count {
            let option = arguments[index]
            index += 1
            guard known.contains(option), given.insert(option).inserted else { throw refusal }
            if option == "--json" { run.json = true; continue }
            guard index < arguments.count, !arguments[index].isEmpty, !known.contains(arguments[index]) else { throw refusal }
            run.fields[options[option]!] = arguments[index]
            index += 1
        }
        guard rule.needs.isSubset(of: given) else { throw refusal }
        run.file = run.fields.removeValue(forKey: "file")
        // `people` is the word of the command. The service knows the audience as `team`, the name of before.
        if run.fields["audience"] == "people" { run.fields["audience"] = "team" }
        // The service reads the path in its own folder, so a relative path names a folder of this shell.
        run.fields["home"] = URL(fileURLWithPath: run.fields["home"]!).path
        return run
    }

    /// The content of the page: the file, or standard input for `-`. It reads one byte more than the limit at most.
    func content() throws -> String {
        let handle = file == "-" ? FileHandle.standardInput : FileHandle(forReadingAtPath: file ?? "")
        var data = Data()
        // A read error stops the command, so a part of the input is never saved as the page.
        while let handle, data.count <= Self.maxContent {
            let part: Data?
            do { part = try handle.read(upToCount: Self.maxContent + 1 - data.count) } catch {
                throw TeamFailure("coconuts page save: the input could not be read. Nothing changed.")
            }
            guard let part, !part.isEmpty else { break }
            data.append(part)
        }
        guard data.count <= Self.maxContent else { throw TeamFailure("coconuts page save: the content is over 512 KB.") }
        guard handle != nil, let text = String(data: data, encoding: .utf8) else {
            throw TeamFailure("coconuts page save: \(TeamTool.shellWord(file ?? "")) is not a file of UTF-8 text.")
        }
        return text
    }
}

extension AgentTool {
    public func page(_ run: PageRun) async -> TeamOutput {
        do {
            let key = run.fields["key"] ?? ""
            switch run.verb {
            case "read":
                let body: [String: Any] = ["home": run.fields["home"]!, "tool": "read_document",
                                           "arguments": run.fields["key"].map { ["key": $0] } ?? [:]]
                do {
                    return TeamOutput(lines: [try Self.text(try await call("POST", "/v1/gateway/tools", body))])
                } catch let failure as TeamFailure where failure.lines == ["This Coconuts turn no longer runs."] {
                    throw TeamFailure("The Coconuts service on this Mac reads no page outside a turn.")
                }
            case "delete":
                let data = try await call("DELETE", "/v1/gateway/document", run.fields)
                if run.json { return TeamOutput(lines: [try Self.text(data)]) }
                let answer = try JSONSerialization.jsonObject(with: data) as? [String: Any] ?? [:]
                return TeamOutput(lines: [answer["status"] as? String == "deleted" ? "Deleted the page \(key)."
                    : "The agent of this folder has no page with the key \(key). Nothing changed."])
            default:
                var body: [String: Any] = run.fields
                body["format"] = run.fields["format"] ?? "markdown"
                body["content"] = try run.content()
                let data = try await call("POST", "/v1/gateway/document", body)
                if run.json { return TeamOutput(lines: [try Self.text(data)]) }
                let answer = try JSONSerialization.jsonObject(with: data) as? [String: Any] ?? [:]
                let version = answer["version"].map { "\($0)" } ?? "?"
                return TeamOutput(lines: [answer["status"] as? String == "saved" ? "Saved the page \(key), version \(version)."
                    : "The page \(key) has this content already. Nothing changed."] + (answer["notes"] as? [String] ?? []))
            }
        } catch let failure as TeamFailure {
            return TeamOutput(lines: failure.lines, status: failure.status)
        } catch {
            return TeamOutput(lines: ["The Coconuts service gave an answer that this tool cannot read. Run coconuts update, "
                                      + "then try again."], status: 1)
        }
    }

    /// The JSON answer of the service, printed for a person or a script (coconuts page, coconuts usage).
    static func text(_ data: Data) throws -> String {
        let answer = try JSONSerialization.jsonObject(with: data)
        let text = try JSONSerialization.data(withJSONObject: answer, options: [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes])
        return String(decoding: text, as: UTF8.self)
    }
}
