import Foundation

/// What a command prints with `--json` when the service has no answer of its own for it: one JSON object with fixed
/// fields in snake case, for an agent that runs the command in a shell. A command whose route answers JSON prints that
/// answer (`coconuts company`, `company create`, `agent new`, `chat`, `page`, `spend`). A failure prints no JSON: its line
/// goes to standard error, and the exit status is not 0.
extension TeamOutput {
    /// One JSON object as the only output. A field without a value is not in it.
    public static func json<Value: Encodable>(_ value: Value) throws -> TeamOutput {
        let encoder = JSONEncoder()
        encoder.keyEncodingStrategy = .convertToSnakeCase
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes]
        return TeamOutput(lines: [String(decoding: try encoder.encode(value), as: UTF8.self)])
    }
}

/// A space in a report: its ID and its name.
public struct SpaceReport: Encodable, Equatable, Sendable {
    public var id: String
    public var name: String

    public init(id: String, name: String) {
        self.id = id
        self.name = name
    }

    init(_ room: TeamRoom) {
        self.init(id: room.room, name: room.name)
    }
}

/// An agent of this Mac in a report: its ID and its name.
public struct AgentReport: Encodable, Equatable, Sendable {
    public var id: String
    public var name: String

    init(_ bot: TeamRooms.MacBot) {
        id = bot.id
        name = bot.name
    }
}

/// `coconuts company join --json`. `already_member` is true when this Mac was in the space before: nothing changed, and
/// the service does not say which space the link names, so `space` is not there.
struct JoinReport: Encodable {
    var joined: Bool
    var alreadyMember: Bool
    var space: SpaceReport?
}

/// `coconuts company leave --json`. Without `--confirm` nothing changes: `left` is false, `effects` says what a leave
/// does, and `commands` has the command that leaves each space. With `--confirm`, `left` is true and `space` is the
/// space that this Mac left.
struct LeaveReport: Encodable {
    var left: Bool
    var space: SpaceReport?
    var effects: [String]?
    var commands: [Choice]?

    struct Choice: Encodable {
        var space: SpaceReport
        var command: String
    }
}

/// `coconuts agent add --json` and `coconuts agent remove --json`: whether the agent is in the space now, and whether
/// this run changed that.
struct AgentSpaceReport: Encodable {
    var agent: AgentReport
    var space: SpaceReport
    var inSpace: Bool
    var changed: Bool
}

/// `coconuts setup company --json`: the space, its agent and the folder of the agent, whether the chat of the agent is
/// on, and the steps that this run did (space, agent, add, chat). A step that found its thing already is not in `made`.
struct SpaceSetupReport: Encodable {
    var space: SpaceReport
    var agent: String
    var folder: String
    var chat: Bool
    var made: [String]
}

extension SpaceSetup.Result {
    public func json() throws -> TeamOutput {
        try .json(SpaceSetupReport(space: SpaceReport(id: room, name: space), agent: agent, folder: folder, chat: chat,
                                   made: made.map(\.rawValue)))
    }
}

/// `coconuts settings phones on|off --json`: the setting, what the service did (`already`, `not_running` or
/// `restarted`), and the lines of the progress.
public struct PhonesReport: Encodable, Equatable, Sendable {
    public var phones: Bool
    public var service: String
    public var messages: [String]

    public init(phones: Bool, outcome: TeamPhones.Outcome, messages: [String]) {
        self.phones = phones
        self.messages = messages
        switch outcome {
        case .already: service = "already"
        case .notRunning: service = "not_running"
        case .restarted: service = "restarted"
        }
    }
}
