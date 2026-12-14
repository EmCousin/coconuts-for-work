import Foundation

/// The login item of the service of Coconut.app: a launch agent plist in `Contents/Library/LaunchAgents`, which the
/// app registers with `SMAppService.agent(plistName:)`. It starts `Contents/Helpers/coconut service`.
public enum Agent: CaseIterable, Sendable {
    case service

    /// The launchd label: `<mac.label_prefix>.service` of the company of this bundle (Company.swift).
    public var rawValue: String { "\(Company.current.labelPrefix).service" }
    public var plistName: String { "\(rawValue).plist" }
}

/// The LaunchAgents that `scripts/host.py install-service` and `scripts/tunnel.py install` write. While one of them
/// exists, it runs Coconuts, and the app does not register its own login items: two copies of the service would share
/// one database.
public enum LegacyAgents {
    public static var labels: [String] { ["local.coconut.agent", "\(Company.current.labelPrefix).tunnel"] }

    public static func present(home: URL = FileManager.default.homeDirectoryForCurrentUser,
                               fileManager: FileManager = .default) -> [String] {
        labels.filter { label in
            let path = home.appendingPathComponent("Library/LaunchAgents/\(label).plist").path
            return fileManager.fileExists(atPath: path)
        }
    }
}
