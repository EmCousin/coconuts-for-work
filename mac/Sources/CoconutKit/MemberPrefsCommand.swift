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

    /// Read the arguments after `member prefs`: at most one member, `--company <name or ID>` (earlier `--space`) and `--json`.
    public static func parse(_ arguments: [String]) throws -> MemberPrefsCommand {
        var positional: [String] = [], space: String?, json = false, index = 0
        while index < arguments.count {
            let argument = arguments[index]
            index += 1
            if argument == "--json" && !json {
                json = true
            } else if ["--company", "--space"].contains(argument) && space == nil && index < arguments.count && !arguments[index].isEmpty {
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
