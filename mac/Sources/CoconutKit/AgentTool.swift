import Foundation

/// The calls of `coconuts page` (PageCommand.swift) and `coconuts usage` (UsageRecord.swift) on the main listener, with
/// the token of `<data>/gateway/bridge.json`, as for `coconuts company` (BridgeTransport).
public struct AgentTool: Sendable {
    let transport: TeamTransport

    public init(transport: TeamTransport) {
        self.transport = transport
    }

    func call(_ method: String, _ path: String, _ body: [String: Any]? = nil) async throws -> Data {
        do {
            return try await TeamTool(transport: transport).call(method, path, body)
        } catch let failure as TeamFailure where failure == .oldService {
            throw TeamFailure("The Coconuts service on this Mac does not take agent commands. Run coconuts update, then "
                              + "coconuts status, then try again.")
        }
    }
}
