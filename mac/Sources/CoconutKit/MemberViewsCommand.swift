import Foundation

/// `coconuts member views`: who looked at the app as which member of a company, and when. Each member of a company can see
/// what another member sees (backend/coconut/view_as.py), and each start writes one line. The service reads the log:
/// `GET /v1/team/rooms/<space>/view-as` on the main listener, with the token of the bridge file.
public struct MemberViewsCommand: Equatable, Sendable {
    public let space: String?
    public let json: Bool

    public static let usage = TeamFailure(lines: ["This is not a form of coconuts member views. Run coconuts help member."],
                                          status: 64)

    /// Read the arguments after `member views`: `--company <name or ID>` (earlier `--space` and `--team`) and `--json`.
    public static func parse(_ arguments: [String]) throws -> MemberViewsCommand {
        var space: String?, json = false, index = 0
        while index < arguments.count {
            let argument = arguments[index]
            index += 1
            if argument == "--json" && !json {
                json = true
            } else if CompanyOption.names.contains(argument) && space == nil && index < arguments.count && !arguments[index].isEmpty {
                space = arguments[index]
                index += 1
            } else {
                throw usage
            }
        }
        return MemberViewsCommand(space: space, json: json)
    }
}

extension TeamTool {
    public func memberViews(_ command: MemberViewsCommand) async -> TeamOutput {
        do {
            let room = try choose(command.space, in: try decode(try await call("GET", "/v1/team/rooms")).rooms)
            let data: Data
            do {
                data = try await call("GET", "/v1/team/rooms/\(path(room.room))/view-as")
            } catch let failure as TeamFailure where failure == .oldService {
                throw TeamFailure("The Coconuts service on this Mac has no views as a member. Run coconuts update, "
                                  + "then try again.")
            }
            if command.json { return TeamOutput(lines: [try AgentTool.text(data)]) }
            let views = (try Self.object(data)["views"] as? [[String: Any]]) ?? []
            if views.isEmpty { return TeamOutput(lines: ["Nobody looked at the app as another member of \(room.name)."]) }
            return TeamOutput(lines: views.map { view in
                "\(view["at"] as? String ?? "?")  \(view["viewer_name"] as? String ?? "?") looked as "
                    + "\(view["member_name"] as? String ?? "?")"
            })
        } catch let failure as TeamFailure {
            return TeamOutput(lines: failure.lines, status: failure.status)
        } catch {
            return TeamOutput(lines: ["The Coconuts service gave an answer that this tool cannot read. Run coconuts "
                                      + "update, then try again."], status: 1)
        }
    }
}
