import Foundation

/// The option that names the company of a command: `--company <name or ID>`, and its two earlier names. Each command
/// that takes one takes all three.
public enum CompanyOption {
    public static let names = ["--company", "--space", "--team"]
}

/// `coconuts company` and the agent commands `coconuts agent new|add|remove|connect-chat|disconnect-chat`: the companies of
/// this Mac, and join, add an agent, remove an agent and leave, for a Mac with no person at it. `coconut team` is the
/// earlier name of all of them, and its words (`new-agent`, `add-agent`, `--team`) are the words that `parse` reads:
/// the tool turns the new words into them (CoconutTool/main.swift).
///
/// The service does the work. The tool calls the team routes on the main listener with the token of
/// `<data>/gateway/bridge.json`, as scripts/team.py does (backend/coconut/team.py, docs/team-log.md). No rule of the team
/// is in the tool: an error of a route prints the text of the service.
///
/// The invite link lets a Mac into a team, so `join` reads it from standard input. No output of the tool has it.
///
/// The service (backend/coconut/service.py) takes no bot from the harness: `new-agent` declares one for the agent
/// folder that it stands for, and `add-agent` and `remove-agent` give it to a team or take it back.
/// `connect-chat` and `disconnect-chat` change the agent folder of a bot, so scripts/team_chat.py runs them under
/// Python (`chatArguments`), not this tool.
public enum TeamCommand: Equatable, Sendable {
    case show(json: Bool, noun: String = "company")
    case create(name: String, memberName: String?, relay: String?, local: Bool = false)
    case join(name: String?)
    case newBot(String, home: String?)
    case addBot(String, team: String?)
    case removeBot(String, team: String?)
    case leave(team: String?, confirm: String?)
    case connectChat(String, confirm: Bool)
    case disconnectChat(String)

    public static let usage = """
        Usage: coconuts company [--json]
               coconuts company create <name> [--member-name <text>] [--local] [--json]
               coconuts company join [--name <text>] [--json]       (the invite link on standard input)
               coconuts company leave --confirm <name of the company> [--company <name or ID>] [--json]
               coconuts agent new <name> [--home <path>] [--json]
               coconuts agent add <agent> [--company <name or ID>] [--json]
               coconuts agent remove <agent> [--company <name or ID>] [--json]
               coconuts agent connect-chat <agent> [--confirm] [--json]
               coconuts agent disconnect-chat <agent> [--json]
        """

    /// The text when `join` gets an argument. It does not repeat the argument, because that can be the link.
    public static let linkArgument = "The invite link is a secret, so coconuts company join reads it from standard input. "
        + "Pipe the link to the command, and do not put it in the command."

    /// The arguments of scripts/team_chat.py for a command that changes the agent folder of a bot, or nil.
    public var chatArguments: [String]? { chatArguments(json: false) }

    /// With `json`, the script prints one JSON object in place of its lines.
    public func chatArguments(json: Bool) -> [String]? {
        let json = json ? ["--json"] : []
        switch self {
        case .connectChat(let bot, let confirm): return ["connect", bot] + (confirm ? ["--confirm"] : []) + json
        case .disconnectChat(let bot): return ["disconnect", bot] + json
        default: return nil
        }
    }

    /// How long the tool waits for each answer of the service. The list only reads (BridgeTransport.listTimeout). Each
    /// other command can call the relay with retries, so it waits as long as scripts/team.py.
    public var timeout: TimeInterval {
        if case .show = self { return BridgeTransport.listTimeout }
        return 180
    }

    /// A command and whether its result is one JSON object (`--json`), for an agent that reads it.
    public struct Request: Equatable, Sendable {
        public var command: TeamCommand
        public var json: Bool
    }

    /// Read the arguments after `team`, without the word of `--json`.
    public static func parse(_ arguments: [String], noun: String = "company") throws -> TeamCommand {
        try request(arguments, noun: noun).command
    }

    /// Read the arguments after `team`. `--company` and `--space` are the same option as `--team`, the earliest name.
    /// `noun` is the name that the person typed for the list (company, or the earlier space or team): the list
    /// prints the words of that name (TeamRoom.lines). Each form takes `--json`, once.
    public static func request(_ arguments: [String], noun: String = "company") throws -> Request {
        var json = false
        let command = try read(arguments, noun: noun, json: &json)
        return Request(command: command, json: json)
    }

    static func read(_ arguments: [String], noun: String, json: inout Bool) throws -> TeamCommand {
        var positional: [String] = []
        var options: [String: String] = [:]
        var confirmed = false
        var local = false
        var index = 0
        while index < arguments.count {
            let argument = arguments[index]
            index += 1
            if argument == "--json" && !json {
                json = true
                continue
            }
            // `--confirm` of connect-chat takes no value: the plan of the command is the question.
            if argument == "--confirm" && arguments.first == "connect-chat" {
                confirmed = true
                continue
            }
            if argument == "--local" && arguments.first == "create" && !local {
                local = true
                continue
            }
            guard argument.hasPrefix("--") else {
                positional.append(argument)
                continue
            }
            var name = argument
            var value: String?
            if let equals = argument.firstIndex(of: "=") {
                name = String(argument[..<equals])
                value = String(argument[argument.index(after: equals)...])
            } else if index < arguments.count {
                value = arguments[index]
                index += 1
            }
            if CompanyOption.names.contains(name) { name = "--team" }
            guard ["--name", "--team", "--confirm", "--home", "--member-name", "--relay"].contains(name), let value, !options.keys.contains(name) else {
                throw TeamFailure.usage
            }
            options[name] = value
        }
        func only(_ allowed: Set<String>) throws {
            guard Set(options.keys).isSubset(of: allowed) else { throw TeamFailure.usage }
        }
        switch positional.first {
        case nil:
            try only([])
            return .show(json: json, noun: noun)
        case "create":
            // --relay names a relay on this Mac, for a test. The usage does not show it.
            try only(["--member-name", "--relay"])
            guard positional.count == 2, !local || options["--relay"] == nil else { throw TeamFailure.usage }
            return .create(name: positional[1], memberName: options["--member-name"], relay: options["--relay"],
                           local: local)
        case "join":
            try only(["--name"])
            guard positional.count == 1 else { throw TeamFailure(lines: [linkArgument], status: 64) }
            return .join(name: options["--name"])
        // The earlier names new-bot, add-bot and remove-bot still work, but the usage does not show them.
        case "new-agent", "new-bot":
            try only(["--home"])
            guard positional.count == 2 else { throw TeamFailure.usage }
            return .newBot(positional[1], home: options["--home"])
        case "add-agent", "remove-agent", "add-bot", "remove-bot":
            try only(["--team"])
            guard positional.count == 2 else { throw TeamFailure.usage }
            return positional[0].hasPrefix("add-") ? .addBot(positional[1], team: options["--team"])
                : .removeBot(positional[1], team: options["--team"])
        case "leave":
            try only(["--team", "--confirm"])
            guard positional.count == 1 else { throw TeamFailure.usage }
            return .leave(team: options["--team"], confirm: options["--confirm"])
        case "connect-chat", "disconnect-chat":
            try only([])
            guard positional.count == 2, positional[0] == "connect-chat" || !confirmed else { throw TeamFailure.usage }
            return positional[0] == "connect-chat" ? .connectChat(positional[1], confirm: confirmed)
                : .disconnectChat(positional[1])
        default:
            throw TeamFailure.usage
        }
    }
}

/// What the tool prints. Status 0 goes to standard output, and any other status to standard error.
public struct TeamOutput: Equatable, Sendable {
    public var lines: [String]
    public var status: Int32

    public init(lines: [String], status: Int32 = 0) {
        self.lines = lines
        self.status = status
    }
}

/// A command that stops: its lines and its exit status.
public struct TeamFailure: Error, Equatable {
    public var lines: [String]
    public var status: Int32 = 1

    public init(lines: [String], status: Int32 = 1) {
        self.lines = lines
        self.status = status
    }

    init(_ line: String) {
        self.init(lines: [line])
    }

    /// One line, as for each other command of the tool. The tool names the command that the person typed in it.
    public static let usage = TeamFailure(lines: ["This is not a form of coconuts company. Run coconuts help company."],
                                          status: 64)
    public static let noHelper = TeamFailure("A part of Coconuts is missing on this Mac (team-helper). Run coconuts update, then try again.")
    /// A service before the team routes, and a service without the harness, refuse the token of the bridge with 401.
    public static let oldService = TeamFailure(
        "The Coconuts service on this Mac does not take company commands. Run coconuts update, then coconuts status, then try again.")
    public static let noAnswer = TeamFailure("The Coconuts service does not answer. Run coconuts status, then try again.")
    public static let notStarted = TeamFailure(
        "The Coconuts service did not start yet. Run coconuts status, then try again.")
    public static let noLink = TeamFailure(
        "Give the invite link on standard input: pipe it to coconuts company join. Do not put the link in the command.")
}

public struct TeamResponse: Sendable {
    public var status: Int
    public var body: Data

    public init(status: Int, body: Data) {
        self.status = status
        self.body = body
    }
}

/// Sends one request to the team routes of the service. A failure is a TeamFailure with the line for a person.
public protocol TeamTransport: Sendable {
    func send(method: String, path: String, body: Data?) async throws -> TeamResponse
}

/// The main listener of the service, with the address and the token that the service writes at each start.
public struct BridgeTransport: TeamTransport {
    public let install: Install
    /// A join and a leave call the relay, with retries, so they can take a while. scripts/team.py waits as long. A
    /// status read asks with a short timeout, so a service that hangs does not hold it.
    public let timeout: TimeInterval

    /// The timeout of the team read of `coconuts status` and of the refresh of the app. The status
    /// must show its other lines soon, and the refresh runs every five seconds.
    public static let readTimeout: TimeInterval = 2

    /// The timeout of `coconuts company` (the list). The list also runs on a full install, whose service holds its lock
    /// for some seconds at a time on a busy Mac (a median of about 4 seconds for one step was measured). A shorter
    /// timeout would say that a healthy service does not answer.
    public static let listTimeout: TimeInterval = 15

    public init(install: Install, timeout: TimeInterval) {
        self.install = install
        self.timeout = timeout
    }

    public func send(method: String, path: String, body: Data?) async throws -> TeamResponse {
        let file = install.data.appendingPathComponent("gateway/bridge.json")
        guard let data = try? Data(contentsOf: file),
              let fields = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
              let address = fields["url"] as? String, let token = fields["token"] as? String,
              let url = URL(string: address + path) else {
            guard install.isInstalled() else { throw TeamFailure("Coconuts is not installed in \(install.root.path).") }
            throw TeamFailure.notStarted
        }
        var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: timeout)
        request.httpMethod = method
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        // The turn of a runner that runs this tool, so the service can refuse a turn of mail from another Mac
        // (bot_profiles.agent_tool). The team routes do not read it.
        if let turn = ProcessInfo.processInfo.environment["COCONUT_TURN"], !turn.isEmpty {
            request.setValue(turn, forHTTPHeaderField: "X-Coconut-Turn")
        }
        if let body {
            request.httpBody = body
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        let session = URLSession(configuration: .ephemeral)
        defer { session.finishTasksAndInvalidate() }
        guard let (answer, response) = try? await session.data(for: request),
              let status = (response as? HTTPURLResponse)?.statusCode else { throw TeamFailure.noAnswer }
        return TeamResponse(status: status, body: answer)
    }
}

/// The answer of `GET /v1/team/rooms`, with the fields that the text shows.
struct TeamRooms: Decodable {
    var rooms: [TeamRoom]
    var helper: Bool?
    /// The bots of this Mac that a team can take. A service before this field does not send it.
    var macBots: [MacBot]?

    struct MacBot: Decodable {
        var id: String
        var name: String
    }
}

struct TeamRoom: Decodable {
    var room: String
    var name: String
    var state: String
    var isAdmin: Bool
    /// The member ID of this Mac in the space.
    var member: String?
    var members: [Member]
    var bots: [Bot]
    var sync: Sync?

    struct Member: Decodable {
        var name: String
        var admin: Bool
        var thisMac: Bool
        /// True for a Mac with no person at it (`bot_only` of the log). A service before this field does not send it.
        var botOnly: Bool?
    }

    struct Bot: Decodable {
        var name: String
        var memberName: String
        var thisMac: Bool
        var botId: String?
    }

    struct Sync: Decodable {
        var error: String?
    }

    /// One fact on each line. `coconuts space` and `coconut team`, the earlier names of the list, keep their first word.
    var lines: [String] { lines(noun: "company") }

    func lines(noun: String) -> [String] {
        var lines = ["\(noun.capitalized): \(name)", "ID: \(room)", "State: \(state)", "This Mac is the admin: \(isAdmin ? "yes" : "no")"]
        for member in members {
            let notes = [member.admin ? "admin" : nil, member.thisMac ? "this Mac" : nil,
                         member.botOnly == true ? "no person" : nil].compactMap { $0 }
            lines.append("Member: \(member.name)" + (notes.isEmpty ? "" : " (\(notes.joined(separator: ", ")))"))
        }
        for bot in bots {
            if bot.thisMac {
                lines.append("Agent: \(bot.name) (this Mac" + (bot.botId.map { ", ID \($0)" } ?? "") + ")")
            } else {
                lines.append("Agent: \(bot.name) (Mac of \(bot.memberName))")
            }
        }
        if bots.isEmpty {
            lines.append("Agents: none")
        }
        if let error = sync?.error {
            lines.append("Sync error: \(error)")
        }
        return lines
    }
}

public struct TeamTool: Sendable {
    /// The texts of the join route when this Mac is in the company already (backend/coconut/team.py, team_join): that
    /// of the service of today, and those of a service with the words of before or after.
    public static let alreadyJoined = ["This Mac is already in this team.", "This Mac is already in this space.",
                                       "This Mac is already in this company."]
    /// What the tool prints for it.
    public static let alreadyMember = "This Mac is already in this company."

    let transport: TeamTransport
    let readLink: @Sendable () -> String?

    /// `readLink` gives the invite link from standard input. Only `join` calls it.
    public init(transport: TeamTransport, readLink: @escaping @Sendable () -> String? = { nil }) {
        self.transport = transport
        self.readLink = readLink
    }

    public func run(_ request: TeamCommand.Request) async -> TeamOutput {
        await run(request.command, json: request.json)
    }

    /// With `json`, the output is one JSON object: the answer of the service where it has one (the list, create and
    /// agent new), else a report of this tool (TeamReports.swift).
    public func run(_ command: TeamCommand, json: Bool = false) async -> TeamOutput {
        do {
            switch command {
            case .show(let listJSON, let noun):
                return try await show(json: listJSON || json, noun: noun)
            case .create(let name, let memberName, let relay, let local):
                return try await create(name: name, memberName: memberName, relay: relay, local: local, json: json)
            case .join(let name):
                return try await join(name: name, json: json)
            case .newBot(let name, let home):
                return try await newBot(name, home: home, json: json)
            case .addBot(let bot, let team):
                return try await addBot(bot, team: team, json: json)
            case .removeBot(let bot, let team):
                return try await removeBot(bot, team: team, json: json)
            case .leave(let team, let confirm):
                return try await leave(team: team, confirm: confirm, json: json)
            case .connectChat, .disconnectChat:
                // The tool runs scripts/team_chat.py for these (TeamCommand.chatArguments).
                return TeamOutput(lines: TeamFailure.usage.lines, status: 64)
            }
        } catch let failure as TeamFailure {
            return TeamOutput(lines: failure.lines, status: failure.status)
        } catch {
            return TeamOutput(lines: ["The Coconuts service gave an answer that this tool cannot read. Run coconuts update, "
                                      + "then try again."], status: 1)
        }
    }

    // Commands

    func show(json: Bool, noun: String = "company") async throws -> TeamOutput {
        let data = try await call("GET", "/v1/team/rooms")
        if json { return TeamOutput(lines: [try AgentTool.text(data)]) }
        let answer = try decode(data)
        var lines = answer.helper == false ? TeamFailure.noHelper.lines : []
        if answer.rooms.isEmpty {
            lines.append("This Mac is in no \(noun).")
        }
        for (number, room) in answer.rooms.enumerated() {
            if number > 0 || answer.helper == false {
                lines.append("")
            }
            lines += room.lines(noun: noun)
        }
        return TeamOutput(lines: lines)
    }

    func join(name: String?, json: Bool = false) async throws -> TeamOutput {
        guard let link = readLink()?.trimmingCharacters(in: .whitespacesAndNewlines), !link.isEmpty else {
            throw TeamFailure.noLink
        }
        // The list first: a service that is down, old or without its helper fails here, before the link leaves the tool.
        if try decode(try await call("GET", "/v1/team/rooms")).helper == false {
            throw TeamFailure.noHelper
        }
        var body: [String: Any] = ["link": link]
        // Without a name, the service keeps its default name for the member.
        if let name {
            body["member_name"] = name
        }
        let data: Data
        do {
            data = try await call("POST", "/v1/team/join", body)
        } catch let failure as TeamFailure where failure.lines.count == 1 && Self.alreadyJoined.contains(failure.lines[0]) {
            if json { return try .json(JoinReport(joined: false, alreadyMember: true, space: nil)) }
            return TeamOutput(lines: [Self.alreadyMember])
        }
        let joined = try JSONDecoder.team.decode(Answer.self, from: data).room
        // The answer of the join has only this Mac. A pass reads the other members, and it waits at most 60 seconds.
        // The tool then checks the rooms, and does not trust the answer of the join alone.
        let after: TeamRooms
        if let synced = try? decode(try await call("POST", "/v1/team/sync", [:])) {
            after = synced
        } else {
            after = try decode(try await call("GET", "/v1/team/rooms"))
        }
        guard let room = after.rooms.first(where: { $0.room == joined.room }) else {
            throw TeamFailure("The service answered, but this Mac is not in \(joined.name). Run coconuts company, "
                              + "then try again.")
        }
        guard room.state == "active" else {
            throw TeamFailure("The join of \(room.name) did not finish. Pipe the same link to coconuts company join "
                              + "again.")
        }
        if json { return try .json(JoinReport(joined: true, alreadyMember: false, space: SpaceReport(room))) }
        return TeamOutput(lines: ["This Mac joined \(room.name)."] + room.lines)
    }

    /// Declare a bot on this Mac. The service checks the name and the home, and takes its own agent folder when the
    /// command gives none.
    func newBot(_ name: String, home: String?, json: Bool = false) async throws -> TeamOutput {
        var body: [String: Any] = ["name": name]
        if let home {
            // The service takes only a full path. A path of the shell is relative to the current folder.
            body["home"] = URL(fileURLWithPath: NSString(string: home).expandingTildeInPath).standardizedFileURL.path
        }
        let data = try await call("POST", "/v1/team/bots", body)
        let bot = try JSONDecoder.team.decode(Declared.self, from: data).bot
        if json { return TeamOutput(lines: [try AgentTool.text(data)]) }
        return TeamOutput(lines: ["This Mac declared the agent \(bot.name) for the agent folder \(bot.home).",
                                  "To add it to a company, run: coconuts agent add \(quoted(bot.name))"])
    }

    func addBot(_ argument: String, team: String?, json: Bool = false) async throws -> TeamOutput {
        let answer = try decode(try await call("GET", "/v1/team/rooms"))
        let room = try choose(team, in: answer.rooms)
        let bot = try match(argument, in: answer.macBots, declare: true)
        func report(changed: Bool) -> AgentSpaceReport {
            AgentSpaceReport(agent: AgentReport(bot), space: SpaceReport(room), inSpace: true, changed: changed)
        }
        if room.bots.contains(where: { $0.thisMac && $0.botId == bot.id }) {
            if json { return try .json(report(changed: false)) }
            return TeamOutput(lines: ["The agent \(bot.name) is already in \(room.name)."])
        }
        _ = try await call("POST", "/v1/team/rooms/\(path(room.room))/bots", ["bot_id": bot.id])
        guard try await shares(bot, in: room) else {
            throw TeamFailure("The service answered, but the agent \(bot.name) is not in \(room.name). Run "
                              + "coconuts company, then try again.")
        }
        if json { return try .json(report(changed: true)) }
        return TeamOutput(lines: ["The agent \(bot.name) is in \(room.name) now."])
    }

    func removeBot(_ argument: String, team: String?, json: Bool = false) async throws -> TeamOutput {
        let answer = try decode(try await call("GET", "/v1/team/rooms"))
        let room = try choose(team, in: answer.rooms)
        // A bot of this Mac in the team can be missing from the list of bots that a team can take, for a short time.
        var bots = answer.macBots
        for shared in room.bots where shared.thisMac {
            if let id = shared.botId, bots?.contains(where: { $0.id == id }) == false {
                bots?.append(.init(id: id, name: shared.name))
            }
        }
        let bot = try match(argument, in: bots)
        func report(changed: Bool) -> AgentSpaceReport {
            AgentSpaceReport(agent: AgentReport(bot), space: SpaceReport(room), inSpace: false, changed: changed)
        }
        guard room.bots.contains(where: { $0.thisMac && $0.botId == bot.id }) else {
            if json { return try .json(report(changed: false)) }
            return TeamOutput(lines: ["The agent \(bot.name) is not in \(room.name)."])
        }
        _ = try await call("DELETE", "/v1/team/rooms/\(path(room.room))/bots/\(path(bot.id))")
        guard try await !shares(bot, in: room) else {
            throw TeamFailure("The service answered, but the agent \(bot.name) is still in \(room.name). Run "
                              + "coconuts company, then try again.")
        }
        if json { return try .json(report(changed: true)) }
        return TeamOutput(lines: ["The agent \(bot.name) is no longer in \(room.name)."])
    }

    /// What a leave does, for each form of `coconuts company leave` without `--confirm`.
    static let leaveEffects = [
        "This Mac deletes its copy of the company and its keys.",
        "The company no longer sees the pages of this Mac.",
        "To join again, this Mac needs a new invite link.",
    ]
    static let leaveNeedsName = "A leave cannot be undone. No person can confirm it here, so the command needs the name "
        + "of the company."

    /// The command that leaves this team without a question. The name alone chooses the team when no other team of this
    /// Mac has the same name. Otherwise the command needs the ID too.
    func leaveCommand(_ room: TeamRoom, in rooms: [TeamRoom]) -> String {
        "coconuts company leave" + (rooms.filter { $0.name == room.name }.count > 1 ? " --company \(quoted(room.room))" : "")
            + " --confirm \(quoted(room.name))"
    }

    func leave(team: String?, confirm: String?, json: Bool = false) async throws -> TeamOutput {
        let answer = try decode(try await call("GET", "/v1/team/rooms"))
        let room: TeamRoom
        let command: String
        if team == nil && answer.rooms.count > 1 {
            // The name after --confirm chooses the team and confirms the leave in one, when exactly one team has it.
            let list = answer.rooms.map { "Company: \($0.name) (ID \($0.room))" }
            // Without --confirm, the plan goes to standard output with exit 0, and each command stands on a line of
            // its own: the last line is a command to run.
            guard let confirm else {
                if json {
                    return try .json(LeaveReport(left: false, effects: Self.leaveEffects, commands: answer.rooms.map {
                        LeaveReport.Choice(space: SpaceReport($0), command: leaveCommand($0, in: answer.rooms) + " --json")
                    }))
                }
                return TeamOutput(lines: [Self.leaveNeedsName] + Self.leaveEffects
                                  + answer.rooms.flatMap { ["To leave \($0.name), run:", leaveCommand($0, in: answer.rooms)] })
            }
            let named = answer.rooms.filter { $0.name == confirm }
            guard named.count == 1 else {
                throw TeamFailure(lines: [(named.isEmpty ? "No company of this Mac has the name \(quoted(confirm))."
                                           : "More than one company of this Mac has the name \(quoted(confirm)).")
                                          + " Nothing changed. Add --company <ID> with the ID of the company:"] + list)
            }
            room = named[0]
            command = leaveCommand(room, in: answer.rooms)
        } else {
            room = try choose(team, in: answer.rooms)
            command = "coconuts company leave" + (answer.rooms.count > 1 ? " --company \(quoted(room.room))" : "")
                + " --confirm \(quoted(room.name))"
        }
        guard let confirm else {
            if json {
                return try .json(LeaveReport(left: false, effects: Self.leaveEffects, commands: [
                    LeaveReport.Choice(space: SpaceReport(room), command: command + " --json"),
                ]))
            }
            return TeamOutput(lines: [Self.leaveNeedsName, "This Mac leaves \(room.name)."] + Self.leaveEffects
                              + ["To leave, run:", command])
        }
        guard confirm == room.name else {
            throw TeamFailure(lines: ["The name after --confirm is not the name of the company, \(room.name). Nothing changed.",
                                      "To leave, run: \(command)"])
        }
        _ = try await call("DELETE", "/v1/team/rooms/\(path(room.room))")
        if try decode(try await call("GET", "/v1/team/rooms")).rooms.contains(where: { $0.room == room.room }) {
            throw TeamFailure("The service answered, but this Mac is still in \(room.name). Run coconuts company, "
                              + "then try again.")
        }
        if json { return try .json(LeaveReport(left: true, space: SpaceReport(room))) }
        return TeamOutput(lines: ["This Mac left \(room.name)."])
    }

    // Steps

    struct Answer: Decodable {
        var room: TeamRoom
    }

    struct Declared: Decodable {
        var bot: Bot

        struct Bot: Decodable {
            var name: String
            var home: String
        }
    }

    /// The team of a command: the one team of this Mac, or the team with this ID or name (case does not matter).
    func choose(_ argument: String?, in rooms: [TeamRoom]) throws -> TeamRoom {
        guard !rooms.isEmpty else { throw TeamFailure("This Mac is in no company.") }
        let list = rooms.map { "Company: \($0.name) (ID \($0.room))" }
        guard let argument else {
            if rooms.count == 1 {
                return rooms[0]
            }
            throw TeamFailure(lines: ["This Mac is in \(rooms.count) companies. Choose one with --company <name or ID>."] + list)
        }
        let byID = rooms.filter { $0.room == argument }
        let found = byID.isEmpty ? rooms.filter { $0.name.caseInsensitiveCompare(argument) == .orderedSame } : byID
        switch found.count {
        case 1:
            return found[0]
        case 0:
            throw TeamFailure(lines: ["No company of this Mac has the name or ID \"\(argument)\". The companies of this Mac:"] + list)
        default:
            throw TeamFailure(lines: ["More than one company of this Mac has the name \"\(argument)\". Give the ID of the "
                                      + "company after --company. The companies of this Mac:"] + list)
        }
    }

    /// The bot with this ID, else the bot with this name (case does not matter). A service without the list of the bots
    /// of this Mac gets the argument as the ID, and it says when no bot has it. On a Mac that runs Coconuts for a team
    /// only (`declare`), a missing bot is not a guess: one line says how to declare it.
    func match(_ argument: String, in bots: [TeamRooms.MacBot]?, declare: Bool = false) throws -> TeamRooms.MacBot {
        guard let bots else { return .init(id: argument, name: argument) }
        let byID = bots.filter { $0.id == argument }
        let found = byID.isEmpty ? bots.filter { $0.name.caseInsensitiveCompare(argument) == .orderedSame } : byID
        if found.isEmpty && declare {
            throw TeamFailure("This Mac has no agent with the name or ID \"\(argument)\". Declare it first: coconuts agent "
                              + "new \(quoted(argument)) --home <the agent folder of the agent>")
        }
        let list = bots.isEmpty ? ["This Mac has no agents that a company can take."] : bots.map { "Agent: \($0.name) (ID \($0.id))" }
        switch found.count {
        case 1:
            return found[0]
        case 0:
            throw TeamFailure(lines: ["No agent of this Mac has the name or ID \"\(argument)\". The agents of this Mac:"] + list)
        default:
            throw TeamFailure(lines: ["More than one agent of this Mac has the name \"\(argument)\". Give the ID of the "
                                      + "agent. The agents of this Mac:"] + list)
        }
    }

    /// True when the rooms, read again, show the bot of this Mac in the room. A 200 alone does not prove a change.
    func shares(_ bot: TeamRooms.MacBot, in room: TeamRoom) async throws -> Bool {
        let rooms = try decode(try await call("GET", "/v1/team/rooms")).rooms
        return rooms.first(where: { $0.room == room.room })?.bots.contains(where: { $0.thisMac && $0.botId == bot.id }) ?? false
    }

    /// One part of a path: each character outside the unreserved set of RFC 3986 is percent-encoded, as
    /// `urllib.parse.quote(part, safe="")` does in scripts/team.py. A bot ID is a UUID with hyphens, which stay.
    func path(_ part: String) -> String {
        part.addingPercentEncoding(withAllowedCharacters: Self.unreserved) ?? part
    }

    static let unreserved = CharacterSet(charactersIn: "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")

    /// Send one request. Return the body of a 200 answer, else throw the text of the service.
    func call(_ method: String, _ path: String, _ body: [String: Any]? = nil) async throws -> Data {
        let data = try body.map { try JSONSerialization.data(withJSONObject: $0) }
        let response = try await transport.send(method: method, path: path, body: data)
        if response.status == 200 {
            return response.body
        }
        let text = ((try? JSONSerialization.jsonObject(with: response.body)) as? [String: Any])?["error"] as? String
        // A service before the team routes checks the token of the bridge as the token of a phone, and refuses it. A
        // 404 of the service names a missing room or bot in its text, so only a 404 without that text is an old service.
        if response.status == 401 || (response.status == 404 && (text == nil || text == "This route was not found.")) {
            throw TeamFailure.oldService
        }
        throw TeamFailure(text ?? "The Coconuts service answered \(response.status).")
    }

    func decode(_ data: Data) throws -> TeamRooms {
        try JSONDecoder.team.decode(TeamRooms.self, from: data)
    }

    func quoted(_ word: String) -> String {
        Self.shellWord(word)
    }

    /// A word for a shell: in single quotes when it has more than letters, digits and `-_.`.
    public static func shellWord(_ word: String) -> String {
        if !word.isEmpty, word.unicodeScalars.allSatisfy({ CharacterSet.alphanumerics.contains($0) && $0.isASCII
                                                           || "-_.".unicodeScalars.contains($0) }) {
            return word
        }
        return "'" + word.replacingOccurrences(of: "'", with: "'\\''") + "'"
    }
}

extension JSONDecoder {
    static var team: JSONDecoder {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        return decoder
    }
}
