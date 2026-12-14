import Foundation

/// `coconuts chat`: the group chats of a company, `chat create` for a new one, `chat add` and `chat remove` for its
/// members, and `chat send` for a message of an agent. The service does the work: `GET`, `POST` and `PATCH
/// /v1/team/rooms/<room>/groups` and `POST /v1/team/rooms/<room>/sends` on the main listener, with the token of
/// the bridge file (backend/coconut/team_groups.py, `_team_route`, and docs/team-log.md, "Group chats of phone
/// members"). No rule of a chat is in the tool: a refusal prints the text of the service.
public enum ChatCommand: Equatable, Sendable {
    case list(space: String?, json: Bool)
    case create(name: String, creator: String, members: [String], agent: String?, space: String?, json: Bool)
    /// `chat add` and `chat remove`: the chat by its ID or its name, and the members that come or go.
    case members(chat: String, add: [String], remove: [String], space: String?, json: Bool)
    /// `chat send`: a message of the agent in a group chat (`chat`), or in its direct chat with a member (`member`).
    /// `text` is the message, or `file` the path that holds it, `-` for standard input.
    case send(chat: String?, member: String?, agent: String, text: String?, file: String?, space: String?, json: Bool)

    public static let usage = TeamFailure(lines: ["This is not a form of coconuts chat. Run coconuts help chat."],
                                          status: 64)

    /// Read the arguments after `chat`. Each option takes one value and comes once. `--with` takes the other members,
    /// with a comma between them.
    public static func parse(_ arguments: [String]) throws -> ChatCommand {
        var positional: [String] = [], options: [String: String] = [:], json = false, index = 0
        while index < arguments.count {
            let argument = arguments[index]
            index += 1
            if argument == "--json" && !json {
                json = true
                continue
            }
            // `-` alone is standard input, the value of `--file`.
            guard argument.hasPrefix("--") else {
                positional.append(argument)
                continue
            }
            // `--space` and `--team` are the earlier names of `--company`.
            let option = CompanyOption.names.contains(argument) ? "--space" : argument
            guard ["--space", "--creator", "--with", "--agent", "--to", "--text", "--file"].contains(option),
                  options[option] == nil, index < arguments.count, !arguments[index].isEmpty else { throw usage }
            options[option] = arguments[index]
            index += 1
        }
        func only(_ allowed: Set<String>) throws {
            guard Set(options.keys).isSubset(of: allowed.union(["--space"])) else { throw usage }
        }
        func names(_ text: String) throws -> [String] {
            let found = text.split(separator: ",").map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty }
            guard !found.isEmpty else { throw usage }
            return found
        }
        let space = options["--space"]
        switch (positional.first, positional.count) {
        case (nil, 0):
            try only([])
            return .list(space: space, json: json)
        case ("create"?, 2):
            try only(["--creator", "--with", "--agent"])
            guard let creator = options["--creator"], let with = options["--with"] else { throw usage }
            return .create(name: positional[1], creator: creator, members: try names(with), agent: options["--agent"],
                           space: space, json: json)
        case ("add"?, 3), ("remove"?, 3):
            try only([])
            let chosen = try names(positional[2])
            return .members(chat: positional[1], add: positional[0] == "add" ? chosen : [],
                            remove: positional[0] == "remove" ? chosen : [], space: space, json: json)
        case ("send"?, 1), ("send"?, 2):
            try only(["--agent", "--to", "--text", "--file"])
            // One place: a group chat, or the member of a direct chat. One source of the words: --text or --file.
            guard let agent = options["--agent"], (positional.count == 2) != (options["--to"] != nil),
                  (options["--text"] == nil) != (options["--file"] == nil) else { throw usage }
            return .send(chat: positional.count == 2 ? positional[1] : nil, member: options["--to"], agent: agent,
                         text: options["--text"], file: options["--file"], space: space, json: json)
        default:
            throw usage
        }
    }
}

extension TeamTool {
    public func chat(_ command: ChatCommand) async -> TeamOutput {
        do {
            switch command {
            case .list(let space, let json):
                let room = try choose(space, in: try decode(try await call("GET", "/v1/team/rooms")).rooms)
                let data = try await chatCall("GET", room)
                if json { return TeamOutput(lines: [try AgentTool.text(data)]) }
                let chats = (try Self.object(data)["groups"] as? [[String: Any]]) ?? []
                if chats.isEmpty { return TeamOutput(lines: ["\(room.name) has no group chat."]) }
                var lines: [String] = []
                for chat in chats {
                    if !lines.isEmpty { lines.append("") }
                    lines += Self.chatLines(chat)
                }
                return TeamOutput(lines: lines)
            case .create(let name, let creator, let members, let agent, let space, let json):
                let room = try choose(space, in: try decode(try await call("GET", "/v1/team/rooms")).rooms)
                var body: [String: Any] = ["name": name, "creator": creator, "members": members]
                // Without an agent, the chat is a chat of people only.
                if let agent { body["agent"] = agent }
                let data = try await chatCall("POST", room, body)
                if json { return TeamOutput(lines: [try AgentTool.text(data)]) }
                guard let chat = try Self.object(data)["group"] as? [String: Any] else { throw ChatAnswer() }
                return TeamOutput(lines: ["The chat \(chat["name"] as? String ?? name) is in \(room.name) now."]
                                  + Self.chatLines(chat).dropFirst())
            case .members(let chat, let add, let remove, let space, let json):
                let room = try choose(space, in: try decode(try await call("GET", "/v1/team/rooms")).rooms)
                let data = try await chatCall("PATCH", room, ["chat": chat, "add": add, "remove": remove])
                if json { return TeamOutput(lines: [try AgentTool.text(data)]) }
                guard let found = try Self.object(data)["group"] as? [String: Any] else { throw ChatAnswer() }
                return TeamOutput(lines: Self.chatLines(found))
            case .send(let chat, let member, let agent, let text, let file, let space, let json):
                let words: String
                if let text {
                    words = text
                } else {
                    let handle = file == "-" ? FileHandle.standardInput : FileHandle(forReadingAtPath: file ?? "")
                    guard let handle, let read = String(data: handle.readDataToEndOfFile(), encoding: .utf8) else {
                        throw TeamFailure("Coconuts could not read \(file ?? "") as text. Nothing was sent.")
                    }
                    words = read
                }
                let room = try choose(space, in: try decode(try await call("GET", "/v1/team/rooms")).rooms)
                var body: [String: Any] = ["agent": agent, "text": words]
                if let chat { body["chat"] = chat }
                if let member { body["member"] = member }
                let data = try await chatCall("POST", room, body, part: "sends")
                if json { return TeamOutput(lines: [try AgentTool.text(data)]) }
                let answer = try Self.object(data)
                let name = answer["agent"] as? String ?? agent
                return TeamOutput(lines: [chat != nil ? "\(name) wrote in the chat \(answer["name"] as? String ?? chat ?? "")."
                                          : "\(name) wrote to \(member ?? "") in their direct chat."])
            }
        } catch let failure as TeamFailure {
            return TeamOutput(lines: failure.lines, status: failure.status)
        } catch {
            return TeamOutput(lines: ["The Coconuts service gave an answer that this tool cannot read. Run coconuts "
                                      + "update, then try again."], status: 1)
        }
    }

    /// An answer of the service without the chat that it made.
    struct ChatAnswer: Error {}

    /// A service before the route, and a service with the phones off, answer 404 without a text of their own.
    func chatCall(_ method: String, _ room: TeamRoom, _ body: [String: Any]? = nil, part: String = "groups") async throws -> Data {
        do {
            return try await call(method, "/v1/team/rooms/\(path(room.room))/\(part)", body)
        } catch let failure as TeamFailure where failure == .oldService {
            throw TeamFailure("The Coconuts service on this Mac does not take chat commands. Turn the phones on with "
                              + "coconuts settings phones on, or run coconuts update, then try again.")
        }
    }

    static func object(_ data: Data) throws -> [String: Any] {
        guard let object = try JSONSerialization.jsonObject(with: data) as? [String: Any] else { throw ChatAnswer() }
        return object
    }

    /// One fact of a group chat on each line: the name, the ID, the members with the one who made it, and the agent.
    static func chatLines(_ chat: [String: Any]) -> [String] {
        let creator = chat["creator"] as? String
        let members = (chat["members"] as? [[String: Any]] ?? []).map { member -> String in
            let name = member["name"] as? String ?? member["member"] as? String ?? "?"
            return name + (creator != nil && member["member"] as? String == creator ? " (made it)" : "")
        }
        return ["Chat: \(chat["name"] as? String ?? "")", "ID: \(chat["id"] as? String ?? "")",
                "Members: \(members.isEmpty ? "none" : members.joined(separator: ", "))",
                "Agent: \(chat["agent_name"] as? String ?? (chat["agent"] is String ? "one that the phones do not see" : "none"))"]
    }
}
