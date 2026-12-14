import Foundation

/// `coconuts member prefs`: what each phone member of a company chose, so the company knows what its people see. The
/// layout of each member and whether the member chose it or follows the default of the company, the text size, the
/// pins and the notifications. The service reads the files of the members:
/// `GET /v1/team/rooms/<space>/prefs` on the main listener, with the token of the bridge file
/// (backend/coconut/member_prefs.py). The tool changes nothing.
public struct MemberPrefsCommand: Equatable, Sendable {
    public let member: String?
    public let space: String?
    public let json: Bool

    public static let usage = TeamFailure(lines: ["This is not a form of coconuts member prefs. Run coconuts help member."],
                                          status: 64)

    /// Read the arguments after `member prefs`: at most one member, `--company <name or ID>` (earlier `--space` and `--team`) and `--json`.
    public static func parse(_ arguments: [String]) throws -> MemberPrefsCommand {
        var positional: [String] = [], space: String?, json = false, index = 0
        while index < arguments.count {
            let argument = arguments[index]
            index += 1
            if argument == "--json" && !json {
                json = true
            } else if CompanyOption.names.contains(argument) && space == nil && index < arguments.count && !arguments[index].isEmpty {
                space = arguments[index]
                index += 1
            } else if argument.hasPrefix("--") {
                throw usage
            } else {
                positional.append(argument)
            }
        }
        guard positional.count <= 1 else { throw usage }
        return MemberPrefsCommand(member: positional.first, space: space, json: json)
    }
}

extension TeamTool {
    public func memberPrefs(_ command: MemberPrefsCommand) async -> TeamOutput {
        do {
            let room = try choose(command.space, in: try decode(try await call("GET", "/v1/team/rooms")).rooms)
            var route = "/v1/team/rooms/\(path(room.room))/prefs"
            if let member = command.member {
                var allowed = CharacterSet.urlQueryAllowed
                allowed.remove(charactersIn: "&=+?#")
                route += "?member=" + (member.addingPercentEncoding(withAllowedCharacters: allowed) ?? "")
            }
            let data: Data
            do {
                data = try await call("GET", route)
            } catch let failure as TeamFailure where failure == .oldService {
                throw TeamFailure("The Coconuts service on this Mac does not list the preferences of the members. "
                                  + "Run coconuts update, then try again. The phones must be on (coconuts settings phones on).")
            }
            if command.json { return TeamOutput(lines: [try AgentTool.text(data)]) }
            let members = (try Self.object(data)["members"] as? [[String: Any]]) ?? []
            if members.isEmpty { return TeamOutput(lines: ["\(room.name) has no phone member."]) }
            return TeamOutput(lines: ["Company: \(room.name)"] + members.flatMap(Self.prefsLines))
        } catch let failure as TeamFailure {
            return TeamOutput(lines: failure.lines, status: failure.status)
        } catch {
            return TeamOutput(lines: ["The Coconuts service gave an answer that this tool cannot read. Run coconuts "
                                      + "update, then try again."], status: 1)
        }
    }

    /// The lines of one member: the name with the member ID, then the layout and each other preference with where it
    /// comes from.
    static func prefsLines(_ member: [String: Any]) -> [String] {
        func by(_ value: [String: Any]?) -> String {
            switch value?["by"] as? String {
            case "choice": return "chosen"
            case "company": return "set by the company"
            case "one_bar": return "from the one bar of before the layouts"
            default: return "the default"
            }
        }
        let layout = member["layout"] as? [String: Any], text = member["text"] as? [String: Any]
        let notifications = member["notifications"] as? [String: Any]
        let pins = member["pins"] as? [String] ?? [], unread = member["unread"] as? [String] ?? []
        var lines = ["", "\(member["name"] as? String ?? "?") (\(member["member"] as? String ?? "?"))",
                     "  Layout: \(layout?["name"] as? String ?? "?") (\(layout?["id"] as? String ?? "?")), \(by(layout))",
                     "  Text size: \(text?["value"] as? String ?? "normal"), \(by(text))"]
        let paused = notifications?["paused_until"] as? String
        lines.append("  Notifications: agents \(notifications?["agents"] as? String ?? "all")"
                     + (paused.map { ", paused until \($0)" } ?? "") + ", \(by(notifications))")
        lines.append("  Pins: " + (pins.isEmpty ? "none" : pins.joined(separator: ", ")))
        lines.append("  Chats with a color: \(member["colors"] as? Int ?? 0)")
        if !unread.isEmpty {
            lines.append("  In the file from before the layouts, read by nothing: " + unread.joined(separator: ", "))
        }
        return lines
    }
}

/// `coconuts member layout <member> [<layout ID>|default]`: the layout of one phone member, and the way for the operator
/// to place the member on a layout of the company. The company sets what its people see, and the member can still
/// choose another of its layouts afterwards. The service does the work: `GET` and `PUT /v1/team/rooms/<space>/prefs`
/// (backend/coconut/member_prefs.py).
public struct MemberLayoutCommand: Equatable, Sendable {
    public let member: String
    /// Nil reads. `default` puts the member back on the default of the company.
    public let layout: String?
    public let space: String?
    public let json: Bool

    public static let usage = TeamFailure(lines: ["This is not a form of coconuts member layout. Run coconuts help member."],
                                          status: 64)

    /// Read the arguments after `member layout`: the member, at most one layout, `--company <name or ID>` and `--json`.
    public static func parse(_ arguments: [String]) throws -> MemberLayoutCommand {
        var positional: [String] = [], space: String?, json = false, index = 0
        while index < arguments.count {
            let argument = arguments[index]
            index += 1
            if argument == "--json" && !json {
                json = true
            } else if CompanyOption.names.contains(argument) && space == nil && index < arguments.count && !arguments[index].isEmpty {
                space = arguments[index]
                index += 1
            } else if argument.hasPrefix("--") {
                throw usage
            } else {
                positional.append(argument)
            }
        }
        guard (1...2).contains(positional.count) else { throw usage }
        return MemberLayoutCommand(member: positional[0], layout: positional.count == 2 ? positional[1] : nil,
                                   space: space, json: json)
    }
}

extension TeamTool {
    public func memberLayout(_ command: MemberLayoutCommand) async -> TeamOutput {
        guard let layout = command.layout else {
            return await memberPrefs(MemberPrefsCommand(member: command.member, space: command.space, json: command.json))
        }
        do {
            let room = try choose(command.space, in: try decode(try await call("GET", "/v1/team/rooms")).rooms)
            let data: Data
            do {
                data = try await call("PUT", "/v1/team/rooms/\(path(room.room))/prefs",
                                      ["member": command.member, "layout": layout == "default" ? NSNull() : layout])
            } catch let failure as TeamFailure where failure == .oldService {
                throw TeamFailure("The Coconuts service on this Mac does not place a member on a layout. Run coconuts "
                                  + "update, then try again. The phones must be on (coconuts settings phones on).")
            }
            if command.json { return TeamOutput(lines: [try AgentTool.text(data)]) }
            guard let member = (try Self.object(data)["members"] as? [[String: Any]])?.first,
                  let now = member["layout"] as? [String: Any] else { throw ChatAnswer() }
            let name = member["name"] as? String ?? command.member
            let which = "\(now["name"] as? String ?? "?") (\(now["id"] as? String ?? "?"))"
            switch now["by"] as? String {
            case "company":
                return TeamOutput(lines: ["\(name) is on the layout \(which) now. \(name) can choose another layout "
                                          + "of the company in Settings."])
            case "one_bar":
                return TeamOutput(lines: ["\(name) has no layout of the company now, and is on \(which), from the one "
                                          + "bar of before the layouts. To move \(name), name a layout."])
            default:
                return TeamOutput(lines: ["\(name) follows the default of the company now: \(which)."])
            }
        } catch let failure as TeamFailure {
            return TeamOutput(lines: failure.lines, status: failure.status)
        } catch {
            return TeamOutput(lines: ["The Coconuts service gave an answer that this tool cannot read. Run coconuts "
                                      + "update, then try again."], status: 1)
        }
    }
}
