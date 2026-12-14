import Foundation

/// `coconuts chat`: the group chats of a company, and `coconuts chat create` for a new one. The service does the work:
/// `GET` and `POST /v1/team/rooms/<room>/groups` on the main listener, with the token of the bridge file
/// (backend/coconut/team_groups.py, `_team_route`, and docs/team-log.md, "Group chats of phone members"). No rule of a
/// chat is in the tool: a refusal prints the text of the service.
public enum ChatCommand: Equatable, Sendable {
    case list(space: String?, json: Bool)
    case create(name: String, creator: String, members: [String], agent: String?, space: String?, json: Bool)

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
            guard argument.hasPrefix("--") else {
                positional.append(argument)
                continue
            }
            // `--space` is the earlier name of `--company`.
            let option = argument == "--company" ? "--space" : argument
            guard ["--space", "--creator", "--with", "--agent"].contains(option), options[option] == nil,
                  index < arguments.count, !arguments[index].isEmpty else { throw usage }
            options[option] = arguments[index]
            index += 1
        }
        if positional.isEmpty {
            guard Set(options.keys).isSubset(of: ["--space"]) else { throw usage }
            return .list(space: options["--space"], json: json)
        }
        guard positional.count == 2, positional[0] == "create", let creator = options["--creator"],
              let with = options["--with"] else { throw usage }
        let members = with.split(separator: ",").map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty }
        guard !members.isEmpty else { throw usage }
        return .create(name: positional[1], creator: creator, members: members, agent: options["--agent"],
                       space: options["--space"], json: json)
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
    func chatCall(_ method: String, _ room: TeamRoom, _ body: [String: Any]? = nil) async throws -> Data {
        do {
            return try await call(method, "/v1/team/rooms/\(path(room.room))/groups", body)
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
