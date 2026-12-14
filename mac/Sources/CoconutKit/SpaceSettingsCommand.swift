import Foundation

/// `coconuts company settings`: what the company shows its people. The layouts that its members choose from
/// (the tabs of each, or the one bar) with the default, and the switches for the parts of the app that the space uses
/// (the AI spend, the group chats, what a chat cost). The service keeps them and checks each change:
/// `GET`, `PUT` and `DELETE /v1/team/rooms/<space>/settings` on the main listener, with the token of the bridge file
/// (backend/coconut/space_settings.py). No rule of a setting is in the tool: a refusal prints the text of the service.
public enum SpaceSettingsCommand: Equatable, Sendable {
    case show(space: String?, json: Bool)
    case set(changes: [Change], space: String?, json: Bool)
    case reset(space: String?, json: Bool)

    /// One change of `set`.
    public enum Change: Equatable, Sendable {
        /// `feature.<name> on|off`.
        case feature(name: String, on: Bool)
        /// `default <layout ID>`.
        case defaultLayout(String)
        /// `layout.<ID> <JSON object>`: a new layout, or the layout with this ID as the object says.
        case layout(id: String, json: String)
        /// `layout.<ID> remove`.
        case remove(id: String)
        /// `layouts <ID>,<ID>...`: the order of the layouts.
        case order([String])
        /// `project.<ID> <name>`: a new project of the space, or the new name of the project with this ID.
        case project(id: String, name: String)
        /// `project.<ID> remove`: the project goes from the list. Its folder stays.
        case removeProject(id: String)
    }

    public static let usage = TeamFailure(lines: ["This is not a form of coconuts company settings. Run coconuts help company."],
                                          status: 64)

    /// Read the arguments after `company settings`. `--space` and `--team` are the earlier names of `--company`.
    public static func parse(_ arguments: [String]) throws -> SpaceSettingsCommand {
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
        guard let verb = positional.first else { return .show(space: space, json: json) }
        let values = Array(positional.dropFirst())
        if verb == "reset" && values.isEmpty { return .reset(space: space, json: json) }
        guard verb == "set", !values.isEmpty, values.count % 2 == 0 else { throw usage }
        var changes: [Change] = []
        for pair in stride(from: 0, to: values.count, by: 2) {
            changes.append(try change(values[pair], values[pair + 1]))
        }
        return .set(changes: changes, space: space, json: json)
    }

    static func change(_ setting: String, _ value: String) throws -> Change {
        let parts = setting.split(separator: ".", omittingEmptySubsequences: false).map(String.init)
        switch (parts.first, parts.count) {
        case ("feature", 2) where !parts[1].isEmpty && ["on", "off"].contains(value):
            return .feature(name: parts[1], on: value == "on")
        case ("default", 1) where !value.isEmpty:
            return .defaultLayout(value)
        case ("layout", 2) where !parts[1].isEmpty:
            return value == "remove" ? .remove(id: parts[1]) : .layout(id: parts[1], json: value)
        case ("project", 2) where !parts[1].isEmpty && !value.isEmpty:
            return value == "remove" ? .removeProject(id: parts[1]) : .project(id: parts[1], name: value)
        case ("layouts", 1):
            return .order(value.split(separator: ",").map { $0.trimmingCharacters(in: .whitespaces) })
        default:
            throw usage
        }
    }

    /// The body of the PUT for these changes, from the layouts and the projects that the space has now. The service
    /// takes each list whole, so a change of one layout or project sends each. A later change of one thing wins.
    static func body(_ changes: [Change], layouts current: [[String: Any]],
                     projects currentProjects: [[String: Any]] = []) throws -> [String: Any] {
        var layouts = current, touched = false, features: [String: Bool] = [:], body: [String: Any] = [:]
        var projects = currentProjects, projectsTouched = false
        func project(_ id: String) -> Int? { projects.firstIndex { $0["id"] as? String == id } }
        func index(_ id: String) -> Int? { layouts.firstIndex { $0["id"] as? String == id } }
        for change in changes {
            switch change {
            case .feature(let name, let on): features[name] = on
            case .defaultLayout(let id): body["default"] = id
            case .layout(let id, let json):
                guard var layout = (try? JSONSerialization.jsonObject(with: Data(json.utf8))) as? [String: Any] else {
                    throw TeamFailure(lines: ["The value of layout.\(id) is one JSON object, such as "
                                              + #"'{"name": "Support desk", "tabs": [{"kind": "page", "name": "Queue", "#
                                              + #""symbol": "", "key": "support"}, {"kind": "chat", "name": "Chat"}]}', "#
                                              + "or the word remove."], status: 64)
                }
                layout["id"] = id
                if let at = index(id) { layouts[at] = layout } else { layouts.append(layout) }
                touched = true
            case .remove(let id):
                guard let at = index(id) else { throw TeamFailure("The company has no layout \(id).") }
                layouts.remove(at: at)
                touched = true
            case .order(let ids):
                guard Set(ids).count == ids.count, Set(ids) == Set(layouts.compactMap { $0["id"] as? String }) else {
                    throw TeamFailure("layouts names each layout of the company once: "
                                      + layouts.compactMap { $0["id"] as? String }.joined(separator: ",") + ".")
                }
                layouts = ids.compactMap { id in index(id).map { layouts[$0] } }
                touched = true
            case .project(let id, let name):
                if let at = project(id) { projects[at]["name"] = name } else { projects.append(["id": id, "name": name]) }
                projectsTouched = true
            case .removeProject(let id):
                guard let at = project(id) else { throw TeamFailure("The company has no project \(id).") }
                projects.remove(at: at)
                projectsTouched = true
            }
        }
        if touched { body["layouts"] = layouts }
        if projectsTouched { body["projects"] = projects }
        if !features.isEmpty { body["features"] = features }
        return body
    }
}

extension TeamTool {
    public func spaceSettings(_ command: SpaceSettingsCommand) async -> TeamOutput {
        do {
            let space: String?, json: Bool
            switch command {
            case .show(let chosen, let asJSON), .reset(let chosen, let asJSON), .set(_, let chosen, let asJSON):
                (space, json) = (chosen, asJSON)
            }
            let room = try choose(space, in: try decode(try await call("GET", "/v1/team/rooms")).rooms)
            let route = "/v1/team/rooms/\(path(room.room))/settings"
            let data: Data
            do {
                switch command {
                case .show: data = try await call("GET", route)
                case .reset: data = try await call("DELETE", route)
                case .set(let changes, _, _):
                    let now = try Self.object(try await call("GET", route))["settings"] as? [String: Any]
                    data = try await call("PUT", route, try SpaceSettingsCommand.body(
                        changes, layouts: now?["layouts"] as? [[String: Any]] ?? [],
                        projects: now?["projects"] as? [[String: Any]] ?? []))
                }
            } catch let failure as TeamFailure where failure == .oldService {
                throw TeamFailure("The Coconuts service on this Mac has no settings of a company. Run coconuts update, "
                                  + "then try again.")
            }
            if json { return TeamOutput(lines: [try AgentTool.text(data)]) }
            let answer = try Self.object(data)
            guard let settings = answer["settings"] as? [String: Any] else { throw ChatAnswer() }
            var lines = Self.settingsLines(settings, space: room.name)
            if let error = answer["error"] as? String { lines.append(error) }
            return TeamOutput(lines: lines)
        } catch let failure as TeamFailure {
            return TeamOutput(lines: failure.lines, status: failure.status)
        } catch {
            return TeamOutput(lines: ["The Coconuts service gave an answer that this tool cannot read. Run coconuts "
                                      + "update, then try again."], status: 1)
        }
    }

    /// One line for the space, one for each layout with its tabs in their order, one for each project, and one for
    /// each switch.
    static func settingsLines(_ settings: [String: Any], space: String) -> [String] {
        var lines = ["Company: \(space)"]
        let standard = settings["default"] as? String
        for layout in settings["layouts"] as? [[String: Any]] ?? [] {
            let id = layout["id"] as? String ?? "?"
            let tabs = (layout["tabs"] as? [[String: Any]] ?? []).map { tab -> String in
                let name = tab["name"] as? String ?? ""
                return tab["kind"] as? String == "chat" ? "\(name) (the chats)" : "\(name) (the page \(tab["key"] as? String ?? ""))"
            }
            let shows = layout["oneBar"] as? Bool == true ? "the one bar" : tabs.joined(separator: ", ")
            lines.append("Layout \(id)\(id == standard ? ", the default" : ""): \(layout["name"] as? String ?? id): \(shows)")
        }
        for project in settings["projects"] as? [[String: Any]] ?? [] {
            let id = project["id"] as? String ?? "?"
            lines.append("Project \(id): \(project["name"] as? String ?? id)")
        }
        let features = settings["features"] as? [String: Any] ?? [:]
        return lines + features.keys.sorted().map {
            "Feature \($0): \(features[$0] as? Bool ?? true ? "on" : "off")"
        }
    }
}
