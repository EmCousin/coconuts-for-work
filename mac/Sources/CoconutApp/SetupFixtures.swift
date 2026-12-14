import CoconutKit
import Foundation

/// `Coconut.app --preview-fixture <step>[:<state>]`: one step of the setup window in one state, with made-up facts and
/// no service, for a screenshot. No button of a fixture does work.
extension SetupModel {
    static let fixtures = [
        "install", "install:python", "install:login", "install:working", "install:failed", "install:unread",
        "install:noanswer", "space", "space:working", "space:failed", "space:chat", "space:joining",
        "phone", "phone:working", "phone:link", "phone:paired", "phone:failed",
        "done", "done:claude", "done:member", "done:other", "done:chat",
        "done:running", "done:stopped", "done:finished", "done:harness", "done:outside", "done:signedout",
    ]

    static func fixture(_ name: String) -> SetupModel? {
        guard fixtures.contains(name) else { return nil }
        let model = SetupModel(app: nil)
        let parts = name.split(separator: ":").map(String.init)
        let state = parts.count > 1 ? parts[1] : ""
        let folder = model.installFolder
        model.names = SpaceSetup.Names(you: "Ada Lovelace", space: "Ada\u{2019}s company", agent: "Coconut",
                                       folder: "/Users/ada/Coconut Spaces/Ada\u{2019}s company")
        var rows = [
            CheckRow(id: "python", title: "Python", detail: "Python is on this Mac.", phase: .done),
            CheckRow(id: "login", title: "Open at login", detail: "Coconuts opens by itself when you log in.", phase: .waiting),
            CheckRow(id: "source", title: "Copy Coconuts to this Mac", detail: "Coconuts goes into \(folder).", phase: .waiting),
            CheckRow(id: "service", title: "Start Coconuts", detail: "Coconuts runs in the background.", phase: .waiting),
        ]
        var status = SetupStatus(python: "/opt/homebrew/bin/python3", install: folder, installed: true, service: .running,
                                 chat: false, phonesOn: false, phoneMembers: [], claudeCode: nil)
        switch parts[0] {
        case "install":
            model.step = .install
            model.installOffered = state.isEmpty
            switch state {
            case "python":
                rows[0].detail = "Coconuts needs Python 3.11 or later, and this Mac does not have it. Install Python, then check again."
                rows[0].phase = .failed
                rows[0].actions = [.getPython, .checkAgain]
            case "login":
                rows[1].detail = "macOS waits for you. Turn Coconuts on in Login Items. This window goes on by itself."
                rows[1].phase = .failed
                rows[1].actions = [.openLoginItems]
            case "working":
                rows[1].phase = .done
                rows[2].detail = "Copying Coconuts to \(folder). This takes a minute or two."
                rows[2].phase = .working
            case "failed":
                rows[1].phase = .done
                rows[2].detail = "Coconuts could not finish the install. Try again."
                rows[2].technical = "The update failed. Previous source and mode were restored; runtime data was not "
                    + "rewound. The service did not pass its loopback health check."
                rows[2].phase = .failed
                rows[2].actions = [.tryAgain]
            case "unread":
                rows = rows.map { CheckRow(id: $0.id, title: $0.title, detail: $0.detail, phase: .done) }
                rows[3].detail = "Coconuts runs, but it could not read your company."
                rows[3].technical = "The Coconuts service does not answer. Run coconut status, then try again."
                rows[3].phase = .failed
                rows[3].actions = [.checkAgain]
            case "noanswer":
                rows = rows.map { CheckRow(id: $0.id, title: $0.title, detail: $0.detail, phase: .done) }
                rows[3].detail = "Coconuts started, but it does not answer. Another program may use its port. Its log is "
                    + "in \(folder)/.runtime/host/logs."
                rows[3].phase = .failed
                rows[3].actions = [.checkAgain]
            default:
                break
            }
        case "space" where state == "chat" || state == "joining":
            model.step = .space
            status.space = state == "chat" ? model.names.space : "Analytical Engines"
            status.spaceState = state == "chat" ? "active" : "joining"
            status.admin = state == "chat"
            if state == "chat" {
                status.agent = model.names.agent
                model.chatOff = true
            } else {
                model.joining = status.space
            }
        case "space":
            model.step = .space
            if state == "working" {
                model.spacePhase = .working
                model.spaceLine = "Adding Coconuts to your company."
            } else if state == "failed" {
                model.spacePhase = .failed
                model.spaceLine = "This network made too many companies. Try again in an hour."
            }
        default:
            status.space = model.names.space
            status.room = String(repeating: "0", count: 64)
            status.memberName = model.names.you
            status.agent = model.names.agent
            status.agentFolder = model.names.folder
            status.chat = true
            status.admin = true
            if name == "done:member" {
                // A Mac in the space of another person, with no agent and no iPhone of its own.
                status.space = "Analytical Engines"
                status.admin = false
                status.agent = nil
                status.agentFolder = nil
                status.chat = false
                model.step = .done
            } else if parts[0] == "done" {
                model.step = .done
                status.phonesOn = true
                status.phoneMembers = [.init(member: "m", name: model.names.you, room: status.room ?? "", phones: 1)]
                model.claudeFound = ["claude", "running", "stopped", "finished", "harness", "outside", "signedout"].contains(state)
                // The end of the set-up: nothing of it, half of it while Claude Code runs or after it stopped, all of it.
                let half = ["running", "stopped", "signedout"].contains(state)
                let all = ["finished", "harness", "outside"].contains(state)
                status.agentRunner = state != ""
                status.runner = RunnerFacts(harness: "mote", label: "mote", installed: true, takesKey: true, key: all,
                                            persona: "SOUL.md", personaThere: half || all)
                if state == "harness" || state == "signedout" {
                    status.runner = RunnerFacts(harness: "claude-code", label: "Claude Code", installed: true,
                                                takesKey: false, key: nil, persona: "CLAUDE.md", personaThere: true,
                                                signedIn: state == "harness")
                    status.runner?.signIn = "Run `claude auth login` in Terminal on this Mac."
                } else if state == "outside" {
                    // A program of the person answers for the agent: no key of Coconuts, no file of Coconuts.
                    status.runner = RunnerFacts(harness: "mote", label: "mote", installed: true, takesKey: true, key: false,
                                                persona: "SOUL.md", personaThere: false)
                    status.outsideAdapter = true
                }
                status.skills = [.init(name: "coconut", state: half || all ? "installed" : "missing")]
                status.github = GitHubFacts(gh: state == "" ? nil : "/opt/homebrew/bin/gh", login: all ? "ada" : nil,
                                            repository: all ? "ada/engine" : nil)
                status.github.asked = true
                model.guideStarted = half && state != "signedout"
                model.guideRuns = state == "running"
                if state == "other" {
                    // The admin of a space whose agent runs on another Mac.
                    status.agent = nil
                    status.agentFolder = nil
                    status.chat = false
                    status.spaceAgents = 1
                    status.otherAgent = "Coconut"
                    status.otherAgentMember = "Mac mini"
                } else if state == "chat" {
                    status.chat = false
                }
            } else {
                model.step = .phone
                switch state {
                case "working": model.phone = .working("Getting this Mac ready for your iPhone.")
                case "link":
                    model.phone = .link("coconut://pair/amaqcaibaeaqcaibaeaqcaibaeaqcaibaeaqcaibaeaqcaibaeaqcaibaeaqcaibaeaqcaibae"
                                        + "aqcaibaeaqcaibaeaqcaibaeaqcaibaeaqcaibaeaqcaibaeaqcaibaeaqcaibaeaqcaibaeaqcaibaeaq",
                                        expires: Date().addingTimeInterval(590))
                case "paired": model.phone = .paired
                case "failed":
                    model.phone = .failed("Coconuts could not reach its server. Check the internet connection, then try again.")
                default: model.phone = .getApp
                }
            }
        }
        if parts[0] != "install" {
            rows = rows.map { CheckRow(id: $0.id, title: $0.title, detail: $0.detail, phase: .done) }
        }
        model.rows = rows
        model.installed = parts[0] != "install"
        model.status = status
        return model
    }
}
