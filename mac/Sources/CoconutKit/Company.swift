import Foundation

/// The company of this Coconut.app: who built it, and so the names that its Macs share (docs/company.md).
///
/// The sources name no company. `scripts/mac_app.py` writes the values of the company file into the Info.plist of
/// the bundle, and the app and the `coconut` tool in `Contents/Helpers` read them there at each start. A binary
/// outside of a bundle (`swift build`, a test) is the example company of `company.example.json`: its preference
/// domain and its labels are not the ones of an installed Coconuts, so it cannot read or change one.
public struct Company: Equatable, Sendable {
    /// The id of the bundle (`bundle_ids.mac`). It is also the preference domain of the app and its tool.
    public let bundleID: String
    /// The start of each launchd label (`mac.label_prefix`): `<prefix>.service`, `<prefix>.relay`, `<prefix>.tunnel`.
    public let labelPrefix: String
    /// The relay of the company (`relay.url`).
    public let relay: String
    /// Where a person gets the iPhone app (`site.iphone_url`): its page in the App Store or in TestFlight.
    public let phoneApp: String

    public static let labelKey = "CoconutLabelPrefix"
    public static let relayKey = "CoconutPushRelayURL"
    public static let phoneAppKey = "CoconutPhoneAppURL"

    /// The example company. scripts/tests/test_company.py keeps these values the same as company.example.json.
    public static let example = Company(bundleID: "com.acme.coconuts.mac", labelPrefix: "com.acme.coconuts.login",
                                        relay: "https://coconuts-relay.acme.example",
                                        phoneApp: "https://testflight.apple.com/join/Example0")

    public init(bundleID: String, labelPrefix: String, relay: String, phoneApp: String) {
        self.bundleID = bundleID
        self.labelPrefix = labelPrefix
        self.relay = relay
        self.phoneApp = phoneApp
    }

    /// The company of an Info.plist, or nil for one that does not name all of it.
    public init?(info: [String: Any]?) {
        guard let bundleID = info?["CFBundleIdentifier"] as? String, !bundleID.isEmpty,
              let labelPrefix = info?[Company.labelKey] as? String, !labelPrefix.isEmpty,
              let relay = info?[Company.relayKey] as? String, !relay.isEmpty,
              let phoneApp = info?[Company.phoneAppKey] as? String, !phoneApp.isEmpty else { return nil }
        self.init(bundleID: bundleID, labelPrefix: labelPrefix, relay: relay, phoneApp: phoneApp)
    }

    /// True for the example company: its relay is a host of `.example`, a name that no real host can have (RFC 2606).
    /// scripts/company.py (`made_up`) and updates/install.sh use the same rule.
    public var isExample: Bool { URL(string: relay)?.host?.hasSuffix(".example") ?? true }

    /// What a build of the example company says in place of a step that would change this Mac.
    public static let exampleRefusal = "This Coconut.app is a build of the example company (company.example.json). "
        + "It runs only as a preview: Coconut.app --preview <folder>. Build it with the company file of your "
        + "deployment to install it (docs/company.md)."

    /// The Info.plist of the bundle around an executable: the app is in Contents/MacOS and the tool in
    /// Contents/Helpers, so the file is one folder up from both.
    public static func read(executable: URL) -> Company? {
        let contents = executable.resolvingSymlinksInPath().deletingLastPathComponent().deletingLastPathComponent()
        return Company(info: NSDictionary(contentsOf: contents.appendingPathComponent("Info.plist")) as? [String: Any])
    }

    /// The company of this process, read once.
    public static let current: Company = {
        let path = Bundle.main.executablePath ?? CommandLine.arguments[0]
        return read(executable: URL(fileURLWithPath: path)) ?? example
    }()
}
