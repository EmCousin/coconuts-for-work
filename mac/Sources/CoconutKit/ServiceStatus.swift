import Foundation

/// What `coconuts status` shows of the service: `GET /v1/team/status` (backend/coconut/service.py, team_status) and
/// the names of the bots of `GET /v1/team/bots`.
public struct TeamServiceStatus: Codable, Equatable, Sendable {
    public var version: String?
    /// False when this Mac has no team helper, so it cannot join or sync a team.
    public var helper: Bool
    public var rooms: [Room]
    /// The names of the bots that this Mac declared.
    public var botNames: [String] = []
    /// Whether each bot answers in the team chat, and whether the adapter of its agent runner takes the messages now.
    public var chats: [Chat] = []

    enum CodingKeys: String, CodingKey {
        case version, helper, rooms
    }

    public struct Room: Codable, Equatable, Sendable {
        public var room: String
        public var name: String
        public var state: String
        public var members: Int
        public var bots: Int
        public var syncedAt: String?
        public var error: String?
        public var socket: Bool

        /// One line for a person: "Example Space (active): 3 members, 2 agents, connected". The socket is a word of
        /// the code, so the line says whether the space is connected.
        public var line: String {
            "\(name) (\(state)): \(Self.count(members, "member")), \(Self.count(bots, "agent")), "
                + (socket ? "connected" : "not connected")
        }

        static func count(_ number: Int, _ noun: String) -> String { "\(number) \(noun)\(number == 1 ? "" : "s")" }
    }

    public struct Chat: Codable, Equatable, Sendable {
        public var bot: String
        /// True after `coconuts agent connect-chat`. A service before the team chat sends no value.
        public var connected: Bool
        /// True while the adapter of the agent runner of the bot polls the service.
        public var adapter: Bool
        /// True while the agent folder of the bot has, or may have, the changes of connect-chat. Without `connected`,
        /// a connect-chat or a disconnect-chat did not finish.
        public var plugin: Bool = false
        /// The fields that the harness of the adapter lacks for the team chat, for example "trusted_inbound", or nil.
        /// The adapter then polls, but takes no message.
        public var lacking: String? = nil

        /// One line for a person, which says what to run when the chat does not work.
        public var line: String {
            let name = TeamTool.shellWord(bot)
            guard connected else {
                guard plugin else {
                    return "Chat of \(bot): off. To turn it on, run: coconuts agent connect-chat \(name)"
                }
                return "Chat of \(bot): not finished. To turn it on, run: coconuts agent connect-chat \(name) "
                    + "--confirm. To turn it off, run: coconuts agent disconnect-chat \(name)"
            }
            if let lacking {
                return "Chat of \(bot): on, but the agent of \(bot) is too old for it (it lacks \(lacking)). Update it, "
                    + "then restart the agent \(bot)."
            }
            return adapter ? "Chat of \(bot): on. The agent takes the messages."
                : "Chat of \(bot): on, but no agent takes the messages. Start the agent \(bot)."
        }
    }

    struct Bots: Decodable {
        struct Bot: Decodable {
            var id: String?
            var name: String
            var chat: Bool?
            var adapter: Bool?
            /// True when an adapter outside Coconuts answers for the agent folder, so the runner of Coconuts does not.
            var outside: Bool?
            var plugin: Bool?
            var home: String?
            var lacking: String?
        }
        var bots: [Bot]
    }

    /// Ask the service with the token of the bridge file, as `coconuts company` does.
    public static func fetch(transport: TeamTransport) async throws -> TeamServiceStatus {
        let tool = TeamTool(transport: transport)
        var status = try JSONDecoder.team.decode(TeamServiceStatus.self, from: try await tool.call("GET", "/v1/team/status"))
        let bots = try JSONDecoder.team.decode(Bots.self, from: try await tool.call("GET", "/v1/team/bots")).bots
        status.botNames = bots.map(\.name)
        status.chats = bots.map { bot in
            let connected = bot.chat ?? false
            return Chat(bot: bot.name, connected: connected, adapter: bot.adapter ?? false, plugin: bot.plugin ?? false,
                        lacking: bot.lacking)
        }
        return status
    }

    /// The read of `coconuts status`: the short timeout of a read, so a service that takes a connection but does not
    /// answer cannot hold the other lines of the status.
    public static func read(install: Install) async -> Result<TeamServiceStatus, TeamFailure> {
        do {
            return .success(try await fetch(transport: BridgeTransport(install: install,
                                                                       timeout: BridgeTransport.readTimeout)))
        } catch let failure as TeamFailure {
            return .failure(failure)
        } catch {
            return .failure(.noAnswer)
        }
    }
}

/// `coconuts status --json`: the install, the service, the relay sidecar of the phones, and the spaces.
public struct StatusReport: Encodable, Equatable {
    public var install: String
    public var service: Status.Service
    public var relay: String
    public var helper: Bool?
    public var bots: [String]?
    public var teamChats: [TeamServiceStatus.Chat]?
    public var teams: [TeamServiceStatus.Room]?
    /// Why the service gave no spaces. The fields `teams`, `team_chats` and `team_error` keep their names: an agent
    /// can read them, and a rename would break it.
    public var teamError: String?

    public init(status: Status, team: Result<TeamServiceStatus, TeamFailure>) {
        install = status.install
        service = status.service
        relay = status.relay
        switch team {
        case .success(let answer):
            helper = answer.helper
            bots = answer.botNames
            teamChats = answer.chats
            teams = answer.rooms
        case .failure(let failure):
            teamError = failure.lines.joined(separator: " ")
        }
    }

    public func json() throws -> String {
        let encoder = JSONEncoder()
        encoder.keyEncodingStrategy = .convertToSnakeCase
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes]
        return String(decoding: try encoder.encode(self), as: UTF8.self)
    }
}

extension StatusText {
    public static let missingHelper = "Coconuts cannot join a company: a part of the app is missing. Run coconuts update."
    public static let noBots = "Agents: none. To add one, run: coconuts agent new <name>"
    public static let noSpaces = "Companies: none. To join one, pipe an invite link to: coconuts company join"
    public static let noAnswer = "Companies: unknown, because the service does not answer."

    /// The plain text of `coconuts status`, for a person or an agent in a terminal: the update lines, the service, the
    /// relay, the agents and each space. A line that needs an action says what to run.
    public static func lines(version: String, preferences: UpdatePreferences, status: Status,
                             team: Result<TeamServiceStatus, TeamFailure>) -> [String] {
        var lines = updateLines(version: version, preferences: preferences)
        lines += serviceLines(status)
        switch team {
        case .success(let answer):
            if !answer.helper {
                lines.append(missingHelper)
            }
            lines.append(answer.botNames.isEmpty ? noBots : "Agents: \(answer.botNames.joined(separator: ", "))")
            lines += answer.chats.map(\.line)
            if answer.rooms.isEmpty {
                lines.append(noSpaces)
            }
            for room in answer.rooms {
                lines.append("Company: \(room.line)")
                if let error = room.error {
                    lines.append("Sync error: \(error)")
                }
            }
        case .failure:
            lines.append(noAnswer)
        }
        return lines
    }
}
