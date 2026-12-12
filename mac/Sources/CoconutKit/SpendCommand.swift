import Foundation

/// `coconuts spend --by <part> [--range day|week|month]`: the spend of the agents of this Mac over time
/// (backend/coconut/spend.py, spend_report), as a table for a person or as the one JSON object of the service with
/// `--json`. `coconuts spend [--days N]` (UsageRecord.swift) stays as it is.
public struct SpendCommand: Equatable, Sendable {
    public enum Part: String, Sendable, CaseIterable { case hour, day, agent, chat, model, kind, turn }

    public var part: Part?
    public var range: String
    /// The minutes east of UTC of the clock that a day follows, or nil for the clock of this Mac.
    public var offset: Int?
    public var json = false

    public static let usage = "This is not a form of coconuts spend. Run coconuts help spend."

    /// True when the arguments after `spend` ask for this view and not for `spend [--days N]`.
    public static func isAsked(_ arguments: [String]) -> Bool {
        arguments.contains { ["--by", "--range", "--tz"].contains($0) }
    }

    public static func parse(_ arguments: [String]) throws -> SpendCommand {
        var part: Part?, range: String?, offset: Int?, json = false, index = 0
        while index < arguments.count {
            let option = arguments[index]
            index += 1
            if option == "--json" && !json {
                json = true
                continue
            }
            guard index < arguments.count else { throw TeamFailure(lines: [usage], status: 64) }
            let value = arguments[index]
            index += 1
            switch option {
            case "--by" where part == nil:
                guard let found = Part(rawValue: value) else { throw TeamFailure(lines: [usage], status: 64) }
                part = found
            case "--range" where range == nil && ["day", "week", "month"].contains(value):
                range = value
            case "--tz" where offset == nil:
                guard let minutes = Int(value), (-840...840).contains(minutes) else {
                    throw TeamFailure(lines: ["coconuts spend: --tz is the minutes east of UTC, from -840 to 840."],
                                      status: 64)
                }
                offset = minutes
            default:
                throw TeamFailure(lines: [usage], status: 64)
            }
        }
        // The hours are those of one day, and the days are those of a week or a month.
        let chosen = range ?? (part == .day ? "week" : "day")
        if (part == .hour && chosen != "day") || (part == .day && chosen == "day") {
            throw TeamFailure(lines: ["coconuts spend: --by hour is for --range day, and --by day for --range week or "
                                      + "month."], status: 64)
        }
        return SpendCommand(part: part, range: chosen, offset: offset, json: json)
    }

    var path: String {
        "/v1/agents/spend?range=\(range)" + (offset.map { "&tz=\($0)" } ?? "")
    }

    // MARK: The table

    static func money(_ value: Any?) -> String {
        guard let number = (value as? NSNumber)?.doubleValue else { return "-" }
        return number > 0 && number < 0.01 ? "<$0.01" : String(format: "$%.2f", number)
    }

    static func count(_ value: Any?) -> String {
        let number = (value as? NSNumber)?.doubleValue ?? 0
        if number >= 1_000_000_000 { return String(format: "%.1fB", number / 1_000_000_000) }
        if number >= 1_000_000 { return String(format: "%.1fM", number / 1_000_000) }
        if number >= 10_000 { return String(format: "%.0fk", number / 1000) }
        return String(Int(number))
    }

    /// The rows as lines, each column as wide as its widest cell. The first column reads from the left, the others
    /// from the right, as numbers do.
    static func table(_ head: [String], _ rows: [[String]]) -> [String] {
        let all = [head] + rows
        let widths = head.indices.map { column in all.map { $0[column].count }.max() ?? 0 }
        return all.map { row in
            row.enumerated().map { column, cell in
                let space = String(repeating: " ", count: widths[column] - cell.count)
                return column == 0 ? cell + space : space + cell
            }.joined(separator: "  ").replacingOccurrences(of: "\\s+$", with: "", options: .regularExpression)
        }
    }

    static func time(_ seconds: Any?, _ offset: Int, _ format: String) -> String {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone(secondsFromGMT: offset * 60)
        formatter.dateFormat = format
        return formatter.string(from: Date(timeIntervalSince1970: (seconds as? NSNumber)?.doubleValue ?? 0))
    }

    static func zone(_ offset: Int) -> String {
        offset == 0 ? "UTC" : String(format: "UTC%@%d:%02d", offset < 0 ? "-" : "+", abs(offset) / 60, abs(offset) % 60)
    }

    /// What a row of `chats` or `turns` is called: a chat of a member by the name of the member, the runs outside a
    /// chat as background work. The service gives no title of a chat to a tool.
    static func chatName(_ row: [String: Any]) -> String {
        let agent = row["agent"] as? String ?? ""
        switch row["kind"] as? String {
        case "direct":
            let thread = row["thread"] as? String ?? "main"
            return "\(agent) with \(row["member_name"] as? String ?? "a member")"
                + (thread == "main" ? "" : " (\(thread.prefix(6)))")
        case "group": return "\(agent) in a group chat (\((row["chat"] as? String ?? row["key"] as? String ?? "").suffix(6)))"
        case "coconuts": return "Coconuts: \(row["title"] as? String ?? "model calls")"
        case "private": return "Private chats"
        default: return "\(agent): background work"
        }
    }

    static func note(_ row: [String: Any]) -> String {
        let free = (row["no_price_turns"] as? NSNumber)?.intValue ?? 0
        return free > 0 ? "\(free) no price" : ""
    }

    /// The lines of the answer for a person: the total with its nuance, then the table of `part`.
    public func lines(_ answer: [String: Any]) -> [String] {
        let total = answer["total"] as? [String: Any] ?? [:]
        let offset = (answer["utc_offset_minutes"] as? NSNumber)?.intValue ?? 0
        let name = range == "day" ? "Today" : range == "week" ? "The last 7 days" : "The last 30 days"
        var lead = "\(name): \(Self.money(total["cost_usd"])) in \(Self.count(total["turns"])) turns"
        if let change = (total["change"] as? NSNumber)?.intValue {
            lead += ", \(change < 0 ? "down" : "up") \(abs(change))% from the same point of the period before"
        }
        var lines = [lead + ". Days of \(Self.zone(offset))."]
        let estimated = (total["estimated_usd"] as? NSNumber)?.doubleValue ?? 0
        let known = (total["known_usd"] as? NSNumber)?.doubleValue ?? 0
        if estimated > 0 {
            lines.append(known > 0
                ? "\(Self.money(estimated)) of it is an estimate from list prices, and \(Self.money(known)) is the cost that the harness gave."
                : "An estimate from list prices.")
        }
        if let free = (total["no_price_turns"] as? NSNumber)?.intValue, free > 0 {
            lines.append(free == 1
                ? "1 turn (\(Self.count(total["no_price_tokens"])) tokens) has no price and is not in the sum."
                : "\(free) turns (\(Self.count(total["no_price_tokens"])) tokens) have no price and are not in the sum.")
        }
        if let pace = total["pace"] as? [String: Any] {
            let days = (pace["days"] as? NSNumber)?.intValue ?? 1
            lines.append("At this pace: \(Self.money(pace["usd"])) \(days == 1 ? "today" : "in 30 days") (a projection).")
        }
        lines.append("")
        func rows(_ key: String) -> [[String: Any]] { answer[key] as? [[String: Any]] ?? [] }
        func share(_ row: [String: Any]) -> String { (row["share"] as? NSNumber).map { "\($0.intValue)%" } ?? "-" }
        switch part ?? (range == "day" ? .hour : .day) {
        case .hour, .day:
            let format = range == "day" ? "HH:00" : "EEE MMM d"
            let now = (answer["now"] as? NSNumber)?.doubleValue ?? 0
            let shown = rows("buckets").filter { (($0["start"] as? NSNumber)?.doubleValue ?? 0) <= now }
            lines += Self.table([range == "day" ? "Hour" : "Day", "Spend", "Turns", "Before", ""], shown.map {
                [Self.time($0["start"], offset, format), Self.money($0["cost_usd"]), Self.count($0["turns"]),
                 Self.money($0["before_usd"]), Self.note($0)]
            })
        case .agent:
            lines += Self.table(["Agent", "Spend", "Share", "Turns", "Tokens", "Before", ""], rows("agents").map {
                [$0["name"] as? String ?? "", Self.money($0["cost_usd"]), share($0), Self.count($0["turns"]),
                 Self.count($0["tokens"]), Self.money($0["before_usd"]), Self.note($0)]
            })
        case .chat:
            lines += Self.table(["Chat", "Spend", "Share", "Turns", "Cache writes", "Output", ""], rows("chats").map {
                let split = $0["split"] as? [String: Any] ?? [:]
                return [Self.chatName($0), Self.money($0["cost_usd"]), share($0), Self.count($0["turns"]),
                        Self.money(split["cache_write_tokens"]), Self.money(split["output_tokens"]), Self.note($0)]
            })
            let listed = rows("chats").count, all = (answer["chat_count"] as? NSNumber)?.intValue ?? listed
            if all > listed { lines.append("The \(listed) dearest of \(all) chats.") }
        case .model:
            lines += Self.table(["Model", "Spend", "Share", "Turns", "Tokens", "Before", ""], rows("models").map {
                let model = $0["model"] as? String ?? ""
                return [model.isEmpty ? "unknown model" : model, Self.money($0["cost_usd"]), share($0),
                        Self.count($0["turns"]), Self.count($0["tokens"]), Self.money($0["before_usd"]), Self.note($0)]
            })
        case .kind:
            let names = ["input": "Input", "output": "Output", "cache_read": "Cache reads", "cache_write": "Cache writes"]
            lines += Self.table(["Kind of token", "Spend", "Share", "Tokens"], rows("kinds").map {
                [names[$0["kind"] as? String ?? ""] ?? ($0["kind"] as? String ?? ""), Self.money($0["cost_usd"]),
                 share($0), Self.count($0["tokens"])]
            })
        case .turn:
            lines += Self.table(["Turn", "When", "Model", "Spend", "Input", "Output", "Cache reads", "Cache writes"],
                                rows("turns").map {
                [Self.chatName($0), Self.time($0["started_at"], offset, range == "day" ? "HH:mm" : "MMM d HH:mm"),
                 $0["model"] as? String ?? "", Self.money($0["cost_usd"]) + ($0["estimated"] as? Bool == true ? "~" : ""),
                 Self.count($0["input_tokens"]), Self.count($0["output_tokens"]), Self.count($0["cache_read_tokens"]),
                 Self.count($0["cache_write_tokens"])]
            })
            if rows("turns").contains(where: { $0["estimated"] as? Bool == true }) {
                lines.append("~ an estimate from list prices.")
            }
        }
        if lines.last == "" { lines.removeLast() }
        return lines
    }
}

extension AgentTool {
    public func spend(_ command: SpendCommand) async -> TeamOutput {
        do {
            let data = try await call("GET", command.path)
            if command.json { return TeamOutput(lines: [try Self.text(data)]) }
            return TeamOutput(lines: command.lines((try JSONSerialization.jsonObject(with: data)) as? [String: Any] ?? [:]))
        } catch let failure as TeamFailure {
            return TeamOutput(lines: failure.lines, status: failure.status)
        } catch {
            return TeamOutput(lines: ["The Coconuts service gave an answer that this tool cannot read. Run coconuts update, "
                                      + "then try again."], status: 1)
        }
    }
}
