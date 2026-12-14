import AppKit
import CoconutKit
import ServiceManagement
import SwiftUI

/// Coconut.app has one window, for the set-up (SetupView), and no Dock icon and no menu (LSUIElement). At rest it shows
/// nothing: it registers the login items, installs the source that it carries after each Sparkle update, and runs
/// Sparkle. A person who opens the app sees the setup window. An agent works with Coconuts through the `coconut` tool in
/// Contents/Helpers, which does each step of the window too.
@MainActor
final class AppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate {
    private var updater: Updater?
    private var model: AppModel?
    private var setup: SetupModel?
    private var window: NSWindow?
    private var preview: PreviewRequest?
    private var signals: [DispatchSourceSignal] = []

    func applicationDidFinishLaunching(_ notification: Notification) {
        do {
            preview = try PreviewRequest.parse(arguments: CommandLine.arguments, standard: Install.standard(environment: [:]))
        } catch {
            FileHandle.standardError.write(Data("\(error)\n".utf8))
            exit(64)
        }
        if let preview {
            // A preview starts no Sparkle and no work of the app. Its window does each step.
            startPreview(preview)
            return
        }
        if Company.current.isExample && !TestIsolation.active {
            // A clone without a company file builds this app. Outside of a preview it would be a second Coconuts.
            FileHandle.standardError.write(Data("\(Company.exampleRefusal)\n".utf8))
            exit(78)
        }
        updater = Updater()
        let model = AppModel()
        self.model = model
        // A new launch that is not a login item, not the install script, not Sparkle and not `coconut update`: a person
        // opened the app on a Mac without Coconuts. Without the login item of the app, a login cannot start it.
        let preferences = UpdatePreferences()
        if !TestIsolation.active && !model.install.isInstalled() && LegacyAgents.present().isEmpty
            && !SetUpRequest.asked(arguments: CommandLine.arguments)
            && !RemoveRequest.asked(arguments: CommandLine.arguments)
            && SMAppService.mainApp.status == .notRegistered
            && preferences.pendingInstall == nil && preferences.pendingRequest == nil {
            showWindow()
        }
    }

    /// A person opened the app again while it runs, from Finder or the Dock: that open makes the app active. `open -g`
    /// (the install script, `coconut update`) sends a reopen too, but the app stays inactive. A launch at login or by
    /// Sparkle is a new launch, and a new launch gets no reopen.
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        if NSApp.isActive { showWindow() }
        return false
    }

    /// The setup window. It opens on the first step that is not complete, or on the state of Coconuts after the set-up.
    private func showWindow() {
        guard !TestIsolation.active else { return }
        if window == nil {
            guard let setup = setup ?? model.map({ SetupModel(app: $0) }) else { return }
            self.setup = setup
            let content = NSHostingController(rootView: SetupView(model: setup))
            content.sizingOptions = [.preferredContentSize]
            let window = NSWindow(contentViewController: content)
            window.styleMask = [.titled, .closable, .miniaturizable, .fullSizeContentView]
            window.title = "Coconuts for Work"
            window.titleVisibility = .hidden
            window.titlebarAppearsTransparent = true
            window.isMovableByWindowBackground = true
            window.isReleasedWhenClosed = false
            window.delegate = self
            window.center()
            self.window = window
            // The app has no menu bar. This menu only gives the window its keys: copy and paste in a field, and close.
            NSApp.mainMenu = Self.keys(quits: preview != nil)
        }
        setup?.appear()
        NSApp.activate(ignoringOtherApps: true)
        window?.makeKeyAndOrderFront(nil)
    }

    func windowWillClose(_ notification: Notification) {
        setup?.disappear()
        if preview != nil { NSApp.terminate(nil) }
    }

    func applicationWillTerminate(_ notification: Notification) {
        model?.previewService?.stop()
    }

    private static func keys(quits: Bool) -> NSMenu {
        let menu = NSMenu()
        let app = NSMenu()
        // Command-Q closes the window. The app keeps running: it holds the updates.
        app.addItem(withTitle: "Close", action: quits ? #selector(NSApplication.terminate(_:)) : #selector(NSWindow.performClose(_:)),
                    keyEquivalent: "q")
        app.addItem(withTitle: "Close Window", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        let edit = NSMenu(title: "Edit")
        edit.addItem(withTitle: "Undo", action: Selector(("undo:")), keyEquivalent: "z")
        edit.addItem(withTitle: "Cut", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        edit.addItem(withTitle: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        edit.addItem(withTitle: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        edit.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        for submenu in [app, edit] {
            let item = NSMenuItem()
            item.submenu = submenu
            menu.addItem(item)
        }
        return menu
    }

    // The preview

    private func startPreview(_ preview: PreviewRequest) {
        if let appearance = preview.appearance {
            NSApp.appearance = NSAppearance(named: appearance == "dark" ? .darkAqua : .aqua)
        }
        if let name = preview.fixture {
            guard let fixture = SetupModel.fixture(name) else {
                FileHandle.standardError.write(Data(("The fixtures are: " + SetupModel.fixtures.joined(separator: ", ") + "\n").utf8))
                exit(64)
            }
            setup = fixture
        } else {
            model = AppModel(preview: preview)
        }
        // A stop of the app from a terminal stops the service of the preview too.
        for number in [SIGTERM, SIGINT] {
            signal(number, SIG_IGN)
            let source = DispatchSource.makeSignalSource(signal: number, queue: .main)
            source.setEventHandler { NSApp.terminate(nil) }
            source.resume()
            signals.append(source)
        }
        showWindow()
        guard let path = preview.snapshot else { return }
        if preview.fixture != nil {
            Task {
                try? await Task.sleep(for: .seconds(1.5))
                self.snapshot(to: path)
                NSApp.terminate(nil)
            }
        } else {
            // A preview with a folder writes the picture at each SIGUSR1, and keeps running.
            signal(SIGUSR1, SIG_IGN)
            let source = DispatchSource.makeSignalSource(signal: SIGUSR1, queue: .main)
            source.setEventHandler { [weak self] in self?.snapshot(to: path) }
            source.resume()
            signals.append(source)
        }
    }

    /// Write a picture of the content of the window, for `--preview-snapshot <file>.png`.
    private func snapshot(to path: String) {
        // A picture never replaces a file.
        guard !FileManager.default.fileExists(atPath: path) else {
            FileHandle.standardError.write(Data("\(path) exists. Coconuts wrote no picture.\n".utf8))
            return
        }
        guard let view = window?.contentView, let image = view.bitmapImageRepForCachingDisplay(in: view.bounds) else { return }
        view.cacheDisplay(in: view.bounds, to: image)
        try? image.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: path))
    }
}

let delegate = AppDelegate()
NSApplication.shared.delegate = delegate
NSApplication.shared.run()
