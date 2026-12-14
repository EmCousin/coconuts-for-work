import AppKit
import CoconutKit
import Foundation
import Observation
import ServiceManagement

/// The state of one part of the set-up.
enum Phase: Equatable {
    case waiting, working, done, failed
}

/// What a person can do about a line of the install step.
enum RowAction: String, Equatable {
    case getPython = "Get Python"
    case checkAgain = "Check Again"
    case openLoginItems = "Open Login Items"
    case tryAgain = "Try Again"
}

/// One line of the install step.
struct CheckRow: Identifiable, Equatable {
    let id: String
    var title: String
    var detail: String
    /// The line of the program behind a failure, under the plain words.
    var technical = ""
    var phase: Phase
    var actions: [RowAction] = []
}

/// The part of the iPhone step that shows.
enum PhoneStage: Equatable {
    /// The code that opens the page of the iPhone app.
    case getApp
    case working(String)
    /// The pairing code, and when it ends.
    case link(String, expires: Date)
    case paired
    case failed(String)
}

/// The setup window: what it shows, and the work behind each button. The steps are the functions of CoconutKit that
/// `coconuts setup`, `coconuts settings phones` and `coconuts member invite` run too. Nothing stores how far the set-up
/// is: each refresh reads it from the Mac (SetupStatus).
@MainActor
@Observable
final class SetupModel {
    /// Where a person gets the iPhone app (README.md).
    static let iPhoneApp = "https://testflight.apple.com/join/BftxmcBQ"
    static let pythonPage = URL(string: "https://www.python.org/downloads/macos/")!

    var step: SetupStatus.Step = .install
    var rows: [CheckRow] = []
    /// The install step offers its button: nothing runs, and Python is there.
    var installOffered = false
    var installed = false
    var names: SpaceSetup.Names
    var spacePhase: Phase = .waiting
    var spaceLine = ""
    var phone: PhoneStage = .getApp
    var status: SetupStatus?
    var claudeFound = false
    /// The Claude Code that the window started with the guide still runs in Terminal.
    var guideRuns = false
    /// This window started the guide, or an earlier one did and it still runs.
    var guideStarted = false
    /// Why the guide did not start, in plain words.
    var guideLine = ""
    /// The person chose a space of their own on a Mac that is already in a space. The form can be closed again.
    var ownSpace = false
    /// The space step shows that the chat of the agent is off, with a button that turns it on: only right after a
    /// set-up of this window used an agent again that has its chat off. In each other case the done page shows it.
    var chatOff = false
    var chatPhase: Phase = .waiting
    var chatLine = ""
    /// The space that this Mac is joining, while the join runs.
    var joining: String?
    let isPreview: Bool
    let installFolder: String

    @ObservationIgnored private let app: AppModel?
    @ObservationIgnored private var python: URL?
    @ObservationIgnored private var lookedForPython = false
    @ObservationIgnored private var loginItems: [LoginItem: SMAppService.Status] = [:]
    @ObservationIgnored private var installing = false
    /// True from a press of the install button to the end of its work, so a second press does nothing.
    @ObservationIgnored private var runsInstall = false
    @ObservationIgnored private var service = Status.Service.notInstalled
    /// The number of the newest refresh. An older read that ends later changes nothing.
    @ObservationIgnored private var refreshes = 0
    @ObservationIgnored private var installFailure: String?
    @ObservationIgnored private var loginFailure: String?
    @ObservationIgnored private var serviceFailure: String?
    /// The install waits until the person allows the login items.
    @ObservationIgnored private var waitsForApproval = false
    @ObservationIgnored private var startedService: Date?
    /// True when the clock of `startedService` runs for a service that is alive and does not answer.
    @ObservationIgnored private var waitsForAnswer = false
    /// The reason of the last reads that the service did not answer, and how many came one after another.
    @ObservationIgnored private var unread: String?
    @ObservationIgnored private var unreadCount = 0
    @ObservationIgnored private var namedSpace = false
    /// A set-up of this window just used an agent again that has its chat off.
    @ObservationIgnored private var chatOffered = false
    @ObservationIgnored private var folderEdited = false
    @ObservationIgnored private let spacesHome: URL
    @ObservationIgnored private var pairsAnother = false
    @ObservationIgnored private var link: PairLink?
    @ObservationIgnored private var loop: Task<Void, Never>?
    @ObservationIgnored private var guideGrace = Date.distantPast
    @ObservationIgnored private var claude: URL?
    @ObservationIgnored private var loginPath: String?
    /// The `gh` command and its account. Asking costs a request to GitHub, so only some refreshes ask.
    @ObservationIgnored private var github = GitHubFacts()
    @ObservationIgnored private var githubAge = 0
    @ObservationIgnored private var pairing: Task<Void, Never>?

    /// The window of the app. `app` nil is a fixture: the state is set by hand, and no button does work.
    init(app: AppModel?) {
        self.app = app
        isPreview = app?.preview != nil || app == nil
        let home = app?.previewService.map { $0.install.root.appendingPathComponent(".runtime/preview-home") }
            ?? Install.homeFolder()
        spacesHome = home
        names = .suggested(fullName: NSFullUserName(), home: home)
        installFolder = Self.short(app?.install.root.path ?? Install.homeFolder().appendingPathComponent("Coconut").path)
        rows = makeRows()
    }

    /// A path with `~` for the home folder, as a person reads it.
    static func short(_ path: String) -> String {
        (path as NSString).abbreviatingWithTildeInPath
    }

    private var install: Install? { app?.install }
    private var helpers: URL { Bundle.main.bundleURL.appendingPathComponent("Contents/Helpers") }
    private var environment: [String: String] {
        app?.previewService?.environment
            ?? LoginEnvironment.make(base: ProcessInfo.processInfo.environment, loginPath: nil)
    }
    private var control: ServiceControl { app?.previewService?.control ?? .loginItem }

    // The refresh

    /// Read the Mac every two seconds while the window shows.
    func appear() {
        guard app != nil, loop == nil else { return }
        loop = Task { [weak self] in
            await self?.findClaude()
            while !Task.isCancelled {
                await self?.refresh()
                try? await Task.sleep(for: .seconds(2))
            }
        }
    }

    func disappear() {
        loop?.cancel()
        loop = nil
        pairing?.cancel()
        pairing = nil
        link = nil
        // A code with no watcher must not show at the next open.
        phone = .getApp
        pairsAnother = false
        ownSpace = false
        chatOffered = false
        if chatPhase != .working {
            chatPhase = .waiting
            chatLine = ""
        }
    }

    private func findClaude() async {
        let found = await Task.detached(priority: .utility) { () -> (String?, URL?) in
            let path = LoginEnvironment.loginPath()
            return (path, ClaudeCode.locate(loginPath: path))
        }.value
        loginPath = found.0
        claude = found.1
        claudeFound = claude != nil
    }

    /// The person installed Claude Code and comes back.
    func checkClaudeAgain() {
        guard app != nil else { return }
        Task { await findClaude() }
    }

    /// Open Terminal with Claude Code and the guide that finishes the set-up. The window opens a `.command` file, as
    /// a double click does, so macOS asks for no permission.
    func startGuide() {
        guard let app, let install, let claude, !guideRuns, status?.agentFolder != nil else { return }
        do {
            let file = try SetupGuide.write(claude: claude, install: install, tool: helpers.appendingPathComponent("coconut"),
                                            standard: app.preview == nil && install == Install.standard())
            guard NSWorkspace.shared.open(file) else {
                guideLine = "Coconuts could not open Terminal. Open \(Self.short(file.path)) yourself."
                return
            }
            guideLine = ""
            guideStarted = true
            guideRuns = true
            // Terminal needs a moment to start the file. Until then the row shows that it runs.
            guideGrace = Date().addingTimeInterval(15)
        } catch let failure as TeamFailure {
            guideLine = failure.lines.joined(separator: " ")
        } catch {
            guideLine = "Coconuts could not start Claude Code. Try again."
        }
    }

    func getClaude() {
        guard app != nil else { return }
        NSWorkspace.shared.open(SetupGuide.installPage)
    }

    func refresh() async {
        guard let app, let install else { return }
        refreshes += 1
        let mine = refreshes
        if python == nil {
            let environment = environment
            let found = await Task.detached { PythonLocator(environment: environment).locate() }.value
            if python == nil { python = found }
            lookedForPython = true
        }
        var items = loginItems
        if app.preview == nil {
            items = await Task.detached(priority: .utility) { LoginItems().statuses() }.value
        }
        // The account of gh, on the last page only.
        if step == .done, claudeFound || guideStarted {
            // Every ten seconds while Claude Code works on it, else once a minute.
            if githubAge % (guideRuns && status?.github.ready != true ? 5 : 30) == 0 {
                let loginPath = loginPath, environment = environment
                github = await Task.detached(priority: .utility) {
                    GitHubFacts.account(loginPath: loginPath, environment: environment)
                }.value
            }
            githubAge += 1
        }
        let read = await SetupStatus.read(install: install, python: python, claudeCode: claude, github: github,
                                          environment: environment)
        guard mine == refreshes else { return }
        let runs = SetupGuide.runs(install: install)
        guideRuns = runs || (guideRuns && Date() < guideGrace)
        if runs { guideStarted = true }
        loginItems = items
        service = read.service
        installed = read.installed
        // A read that the service did not answer says nothing about the space: the window keeps what it knew.
        if read.unread == nil || status == nil { status = read }
        unread = read.service == .running ? read.unread : nil
        unreadCount = unread == nil ? 0 : unreadCount + 1
        if read.service == .running {
            serviceFailure = nil
            startedService = nil
            waitsForAnswer = false
        } else if waitsForAnswer, read.service == .stopped || read.service == .notInstalled {
            // The process that did not answer is gone: the step offers its start again.
            waitsForAnswer = false
            serviceFailure = nil
            startedService = nil
        } else if read.service == .starting, startedService == nil, serviceFailure == nil {
            // A process is alive and does not answer. It gets the same 90 seconds as a start of the window.
            startedService = Date()
            waitsForAnswer = true
        } else if let startedService, Date().timeIntervalSince(startedService) > 90, !installing {
            // A live process is never started again from here: another program may hold its port.
            waitsForAnswer = read.service == .starting
            serviceFailure = waitsForAnswer
                ? "Coconuts started, but it does not answer. Another program may use its port. Its log is in "
                    + "\(Self.short(install.logs.path))."
                : "Coconuts did not start. Its log is in \(Self.short(install.logs.path))."
            self.startedService = nil
        }
        // A failure of the button counts only while the chat is still off.
        if read.unread == nil, read.agent == nil || read.chat {
            chatOffered = false
            if chatPhase == .failed {
                chatPhase = .waiting
                chatLine = ""
            }
        }
        // A set-up that stopped after the space goes on with the name of that space.
        if !namedSpace, !ownSpace, spacePhase == .waiting, read.step == .space, read.admin, let space = read.space {
            namedSpace = true
            names.space = space
            spaceNameChanged()
        }
        if waitsForApproval, loginItems[.agent(.service)] == .enabled {
            waitsForApproval = false
            Task { await runInstall() }
        }
        show()
    }

    /// Work out the step and the lines from what the last refresh read.
    private func show() {
        rows = makeRows()
        let busy = runsInstall || installing || waitsForApproval || (startedService != nil && serviceFailure == nil)
        // A service that starts is not offered a second start.
        installOffered = python != nil && !busy && status?.step == .install && service != .starting
        chatOff = false
        joining = nil
        if spacePhase == .working || spacePhase == .failed || ownSpace {
            step = .space
        } else if chatOffered, status?.agent != nil, status?.chat == false {
            step = .space
            chatOff = true
        } else if status?.step == .joining {
            step = .space
            joining = status?.space
        } else if pairsAnother {
            step = .phone
        } else if let known = status?.step, known != .unknown {
            step = known
        } else {
            // Nothing is known yet: the first step shows what the window waits for.
            step = .install
        }
        if app?.preview?.auto == true {
            // `--preview-auto`: press the main button of the step.
            if step == .install, installOffered {
                startInstall()
            } else if step == .space, chatOff, chatPhase == .waiting {
                turnChatOn()
            } else if step == .space, joining == nil, !chatOff, spacePhase == .waiting {
                createSpace()
            } else if step == .phone, phone == .getApp, pairing == nil {
                startPairing()
            } else if step == .done, claudeFound, !guideStarted, guideLine.isEmpty, status?.agentFolder != nil,
                      status?.finished != true {
                startGuide()
            }
        }
    }

    private func makeRows() -> [CheckRow] {
        var python = CheckRow(id: "python", title: "Python", detail: "Looking for Python on this Mac.", phase: .working)
        if self.python != nil {
            python.detail = "Python is on this Mac."
            python.phase = .done
        } else if lookedForPython {
            python.detail = "Coconuts needs Python 3.11 or later, and this Mac does not have it. Install Python, then check again."
            python.phase = .failed
            python.actions = [.getPython, .checkAgain]
        }
        var login = CheckRow(id: "login", title: "Open at login",
                             detail: "Coconuts opens by itself when you log in.", phase: .waiting)
        if app?.preview != nil {
            login.detail = "A preview adds no login item."
            login.phase = .done
        } else if !LegacyAgents.present().isEmpty {
            login.detail = "An earlier set-up opens Coconuts when you log in."
            login.phase = .done
        } else if loginItems[.agent(.service)] == .enabled {
            login.phase = .done
        } else if loginItems.values.contains(.requiresApproval) {
            login.detail = "macOS waits for you. Turn Coconuts on in Login Items. This window goes on by itself."
            login.phase = .failed
            login.actions = [.openLoginItems]
        } else if let loginFailure {
            login.detail = loginFailure
            login.phase = .failed
            login.actions = [.tryAgain]
        }
        var source = CheckRow(id: "source", title: "Copy Coconuts to this Mac",
                              detail: "Coconuts goes into \(installFolder).", phase: .waiting)
        if installed {
            source.detail = "Coconuts is in \(installFolder)."
            source.phase = .done
        } else if installing {
            source.detail = "Copying Coconuts to \(installFolder). This takes a minute or two."
            source.phase = .working
        } else if let installFailure {
            source.detail = "Coconuts could not finish the install. Try again."
            source.technical = installFailure
            source.phase = .failed
            source.actions = [.tryAgain]
        }
        var run = CheckRow(id: "service", title: "Start Coconuts",
                           detail: "Coconuts runs in the background.", phase: .waiting)
        if service == .running, let unread, unreadCount >= 3, status?.unread != nil {
            // The service runs, and nothing is known about the space: each read failed since the window opened.
            run.detail = "Coconuts runs, but it could not read your company."
            run.technical = unread
            run.phase = .failed
            run.actions = [.checkAgain]
        } else if service == .running {
            run.detail = "Coconuts runs."
            run.phase = .done
        } else if let serviceFailure {
            run.detail = serviceFailure
            run.phase = .failed
            run.actions = [waitsForAnswer ? .checkAgain : .tryAgain]
        } else if installed, startedService != nil || installing || service == .starting {
            run.detail = "Starting Coconuts."
            run.phase = .working
        }
        return [python, login, source, run]
    }

    // The install

    func act(_ action: RowAction) {
        guard app != nil else { return }
        switch action {
        case .getPython:
            NSWorkspace.shared.open(Self.pythonPage)
        case .checkAgain:
            lookedForPython = false
            // The clock of a service that does not answer starts again. Nothing starts the service.
            serviceFailure = nil
            startedService = nil
            unreadCount = 0
            show()
            Task { await refresh() }
        case .openLoginItems:
            SMAppService.openSystemSettingsLoginItems()
        case .tryAgain:
            startInstall()
        }
    }

    func startInstall() {
        Task { await runInstall() }
    }

    /// Add the login items, copy Coconuts to the install folder, and start it. A preview adds no login item, and runs
    /// the service as a child of the app.
    private func runInstall() async {
        guard let app, let install, !runsInstall, !installing, python != nil else { return }
        runsInstall = true
        defer {
            runsInstall = false
            show()
        }
        installFailure = nil
        loginFailure = nil
        serviceFailure = nil
        if app.preview == nil, LegacyAgents.present().isEmpty {
            UserDefaults.standard.set(true, forKey: AppModel.startAtLoginKey)
            loginFailure = app.registerIfNeeded(beforeInstall: true)
            loginItems = await Task.detached(priority: .utility) { LoginItems().statuses() }.value
            guard loginItems[.agent(.service)] == .enabled else {
                // The refresh goes on when the person allowed the login items.
                waitsForApproval = loginItems.values.contains(.requiresApproval)
                if !waitsForApproval, loginFailure == nil { loginFailure = "Coconuts could not add its login items." }
                return
            }
            loginFailure = nil
        }
        if !install.isInstalled() {
            installing = true
            show()
            installFailure = await app.update(ifNeeded: false, setUp: true)
            installing = false
            guard installFailure == nil else { return }
        } else if app.preview == nil, LegacyAgents.present().isEmpty {
            // The files are there. Start the login item again only when no process of the service is alive: a
            // service that starts, or that is slow to answer, keeps its running turns.
            let control = control
            _ = await Task.detached {
                StatusReader(install: install).read(healthy: false).service == .stopped ? control.restart() : true
            }.value
        }
        startedService = Date()
        if let service = app.previewService {
            serviceFailure = await Task.detached { service.start() }.value
        }
        await refresh()
    }

    // The space

    /// A space of their own, for a person whose Mac is already in the space of another person.
    func makeOwnSpace() {
        guard app != nil else { return }
        spacePhase = .waiting
        spaceLine = ""
        ownSpace = true
        step = .space
    }

    func cancelOwnSpace() {
        guard spacePhase != .working else { return }
        ownSpace = false
        spacePhase = .waiting
        show()
    }

    // The space

    /// The folder follows the name of the space until the person chooses a folder.
    func spaceNameChanged() {
        if !folderEdited { names.folder = SpaceSetup.Names.folder(space: names.space, home: spacesHome) }
    }

    func chooseFolder() {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.canCreateDirectories = true
        panel.prompt = "Choose"
        panel.message = "Choose the folder of the agent."
        if panel.runModal() == .OK, let url = panel.url {
            names.folder = url.path
            folderEdited = true
        }
    }

    func createSpace() {
        guard let app, let install, spacePhase != .working else { return }
        if let problem = names.problem {
            spacePhase = .failed
            spaceLine = problem
            return
        }
        spacePhase = .working
        spaceLine = "Setting up your company."
        step = .space
        let names = names, relay = app.preview?.relay
        Task {
            do {
                try PreviewRequest.checkRelay(install: install, relay: relay)
                let result = try await SpaceSetup.run(names, transport: BridgeTransport(install: install, timeout: 180),
                                                      relay: relay) { [weak self] step in
                    Task { @MainActor in self?.spaceLine = Self.line(step, names) }
                }
                // The agent was there with its chat off, for example from a set-up that stopped: the step says so.
                chatOffered = !result.chat
                spacePhase = .done
                spaceLine = ""
                ownSpace = false
            } catch let failure as TeamFailure {
                spacePhase = .failed
                spaceLine = [TeamFailure.noAnswer, .notStarted].contains(failure)
                    ? "Coconuts does not answer. Wait a moment, then try again." : failure.lines.joined(separator: " ")
            } catch {
                spacePhase = .failed
                spaceLine = "Coconuts could not set up your company. Try again."
            }
            await refresh()
        }
    }

    /// Turn the chat of the agent on, as `coconut team connect-chat <agent> --confirm` does.
    func turnChatOn() {
        guard app != nil, let install, let python, let agent = status?.agentID ?? status?.agent,
              chatPhase != .working else { return }
        chatPhase = .working
        chatLine = ""
        let environment = environment
        Task {
            let failure = await Task.detached { () -> String? in
                do {
                    try SpaceSetup.connectChat(agent: agent, install: install, python: python, environment: environment)
                    return nil
                } catch let failure as TeamFailure {
                    return failure.lines.joined(separator: " ")
                } catch {
                    return "Coconuts could not turn the chat on. Try again."
                }
            }.value
            chatPhase = failure == nil ? .waiting : .failed
            chatLine = failure ?? ""
            await refresh()
        }
    }

    /// Leave the chat off, and go on with the set-up.
    func leaveChatOff() {
        chatOffered = false
        show()
    }

    private static func line(_ step: SpaceSetup.Step, _ names: SpaceSetup.Names) -> String {
        switch step {
        case .space: "Setting up your company."
        case .agent: "Making the folder of \(names.agent)."
        case .add: "Adding \(names.agent) to your company."
        case .chat: "Turning on the chat with \(names.agent)."
        }
    }

    // The iPhone

    func pairAnother() {
        pairsAnother = true
        phone = .getApp
        step = .phone
    }

    /// Turn the phones on, then show a pairing code and wait for the iPhone.
    func startPairing() {
        guard let install, app != nil else { return }
        pairing?.cancel()
        phone = .working("Getting this Mac ready for your iPhone.")
        let helpers = helpers, control = control, environment = environment, relay = app?.preview?.relay
        pairing = Task {
            let failure = await Task.detached { () -> String? in
                do {
                    try TeamPhones.set(true, install: install, helpers: helpers, control: control,
                                       environment: environment, relay: relay) { _ in }
                    return nil
                } catch let failure as TeamPhones.Failure {
                    return Self.plain(failure)
                } catch {
                    return "Coconuts could not get ready for your iPhone. Try again."
                }
            }.value
            // The window closed while the service started again.
            if Task.isCancelled { return }
            if let failure {
                phone = .failed(failure)
                return
            }
            await watchLinks()
        }
    }

    /// Words for a person. The lines of the tool name parts that a person never sees.
    nonisolated private static func plain(_ failure: TeamPhones.Failure) -> String {
        switch failure {
        case .previewRelay(let line): line
        case .noRoute: "Coconuts could not reach its server. Check the internet connection, then try again."
        case .noPython: "Coconuts needs Python 3.11 or later, and this Mac does not have it."
        case .turnsRunning: "Your agent is still at work. Try again in a few minutes."
        case .notInstalled, .otherInstall, .outsideLoginItem, .noWrite, .noRemove, .noRestart, .notServed:
            "Coconuts could not get ready for your iPhone. Try again."
        }
    }

    /// Show a code, look each second whether the iPhone used it, and make a new code when one ends.
    private func watchLinks() async {
        guard let install else { return }
        while !Task.isCancelled {
            await refresh()
            guard let python, let status, let room = status.room else {
                phone = .failed("Coconuts could not make a pairing code. Try again.")
                return
            }
            let words = PairLink.memberWords(name: status.memberName ?? names.you, room: room,
                                             phoneMembers: status.phoneMembers)
            let launch = Launch.pairingSetup(install: install, python: python, environment: environment, member: words,
                                             link: true)
            let made = await Task.detached { () -> Result<PairLink, PairLink.Failure> in
                do {
                    return .success(try PairLink.make(launch: launch, keepErrors: true))
                } catch let failure as PairLink.Failure {
                    return .failure(failure)
                } catch {
                    return .failure(.refused(nil))
                }
            }.value
            // The window closed while Python made the code: a code that nobody watches must not show.
            if Task.isCancelled { return }
            guard case .success(let link) = made else {
                if case .failure(.refused(let line?)) = made {
                    phone = .failed(line)
                } else {
                    phone = .failed("Coconuts could not make a pairing code. Try again.")
                }
                return
            }
            self.link = link
            phone = .link(link.link, expires: Date(timeIntervalSince1970: link.expires))
            while !Task.isCancelled, !link.isOver() {
                if await Task.detached(operation: { link.isUsed(install: install) }).value {
                    phone = .paired
                    await refresh()
                    try? await Task.sleep(for: .seconds(2))
                    pairsAnother = false
                    await refresh()
                    return
                }
                // The iPhone paired in another way, for example with coconut pair: the set-up is complete.
                if !pairsAnother, self.status?.step == .done { return }
                try? await Task.sleep(for: .seconds(1))
            }
        }
    }
}
