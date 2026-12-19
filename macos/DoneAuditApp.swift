// DoneAudit macOS App
// 只做一件事：监听所有 AI。开关打开后，只记录开启后给 AI 的新任务
// （历史对话不载入），按 AI 分列表显示每条任务到底有没有做到，
// 新记录发系统通知。
import SwiftUI
import AppKit
import UserNotifications

struct AgentInfo: Identifiable {
    let id: String; let name: String; let category: String
    let sessionFiles: Int; let latest: String
}
struct RecordItem: Identifiable {
    let id = UUID(); let time: String; let agent: String; let agentKey: String
    let category: String
    let instruction: String; let output: String; let headline: String; let verdict: String
}

@MainActor
final class AuditModel: ObservableObject {
    @Published var masterOn = UserDefaults.standard.bool(forKey: "masterOn")
    @Published var agents: [AgentInfo] = []
    @Published var records: [RecordItem] = []
    @Published var disabledKeys: Set<String> =
        Set(UserDefaults.standard.stringArray(forKey: "disabledKeys") ?? [])
    private var listenTimer: Timer?

    func start() {
        UNUserNotificationCenter.current()
            .requestAuthorization(options: [.alert, .sound]) { _, _ in }
        scanAgents()
        if masterOn { startListening(reset: false) }  // 重开：已有对话作历史，不载入
    }

    func setMaster(_ on: Bool) {
        masterOn = on
        UserDefaults.standard.set(on, forKey: "masterOn")
        if on {
            records = []  // 开关打开：清旧记录，只记之后的新任务
            startListening(reset: true)
        } else { listenTimer?.invalidate(); listenTimer = nil }
    }
    func toggleAgent(_ key: String, _ on: Bool) {
        if on { disabledKeys.remove(key) } else { disabledKeys.insert(key) }
        UserDefaults.standard.set(Array(disabledKeys), forKey: "disabledKeys")
    }
    private func runPython(_ args: [String]) -> Data? {
        let pkg = Bundle.main.resourceURL?
            .appendingPathComponent("doneaudit-pkg").path ?? ""
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        process.arguments = ["-m", "doneaudit"] + args
        var env = ProcessInfo.processInfo.environment
        env["PYTHONPATH"] = pkg
        process.environment = env
        let pipe = Pipe(); process.standardOutput = pipe; process.standardError = pipe
        guard (try? process.run()) != nil else { return nil }
        // read BEFORE waiting: records JSON can exceed the pipe buffer,
        // waiting first deadlocks (child blocks writing, parent blocks waiting)
        let data = pipe.fileHandleForReading.readDataToEndOfFile()
        process.waitUntilExit()
        return data
    }
    private func parseAgents(_ arr: [[String: Any]]) -> [AgentInfo] {
        arr.map { AgentInfo(id: $0["key"] as? String ?? "?",
            name: $0["name"] as? String ?? "?",
            category: $0["category"] as? String ?? "",
            sessionFiles: $0["session_files"] as? Int ?? 0,
            latest: $0["latest"] as? String ?? "") }
    }
    func scanAgents() {
        guard let data = runPython(["agents", "--json"]),
              let arr = try? JSONSerialization.jsonObject(with: data) as? [[String: Any]]
        else { return }
        agents = parseAgents(arr)
    }
    private func startListening(reset: Bool) {
        scanAgents()
        // reset=开关刚打开（清记录+历史基线）；否则 App 重开只建历史基线
        pollListen(extra: reset ? ["--reset"] : ["--baseline"])
        listenTimer?.invalidate()
        listenTimer = Timer.scheduledTimer(withTimeInterval: 5, repeats: true) { [weak self] _ in
            Task { @MainActor in self?.pollListen() }
        }
    }
    private func pollListen(extra: [String] = []) {
        guard masterOn else { return }
        let enabled = agents.map(\.id).filter { !disabledKeys.contains($0) }
        var args = ["listen", "--once", "--json"] + extra
        if !enabled.isEmpty { args += ["--only", enabled.joined(separator: ",")] }
        guard let data = runPython(args),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any]
        else { return }
        if let arr = obj["agents"] as? [[String: Any]] {
            agents = parseAgents(arr)
        }
        if let recs = obj["records"] as? [[String: Any]] {
            records = recs.map { RecordItem(
                time: $0["time"] as? String ?? "", agent: $0["agent"] as? String ?? "",
                agentKey: $0["agent_key"] as? String ?? "",
                category: $0["category"] as? String ?? "",
                instruction: $0["instruction"] as? String ?? "",
                output: $0["output"] as? String ?? "",
                headline: $0["headline"] as? String ?? "",
                verdict: $0["verdict"] as? String ?? "") }
        }
        for r in (obj["new"] as? [[String: Any]] ?? []) {
            notify("\(r["agent"] as? String ?? "AI")：\(r["headline"] as? String ?? "")")
        }
    }

    private func notify(_ body: String) {
        let content = UNMutableNotificationContent()
        content.title = "DoneAudit 检查结果"
        content.body = body
        content.sound = .default
        let req = UNNotificationRequest(identifier: UUID().uuidString,
                                        content: content, trigger: nil)
        UNUserNotificationCenter.current().add(req)
    }
}

struct ContentView: View {
    @StateObject private var model = AuditModel()

    var body: some View {
        ScrollView {
        VStack(alignment: .leading, spacing: 14) {
            HStack {
                VStack(alignment: .leading, spacing: 2) {
                    Text("监听所有 AI").font(.title2).bold()
                    Text(model.masterOn
                         ? "开关已打开：只记录开启后给 AI 的新任务，历史对话不载入"
                         : "打开开关后，只记录你之后给 AI 的新任务，不载入以前的对话")
                        .foregroundColor(.secondary).font(.caption)
                }
                Spacer()
                Toggle("", isOn: Binding(get: { model.masterOn },
                                         set: { model.setMaster($0) }))
                    .toggleStyle(.switch).controlSize(.large)
            }
            ForEach(Array(Set(model.agents.map(\.category))).sorted(), id: \.self) { cat in
                Text(cat).font(.headline)
                ForEach(model.agents.filter { $0.category == cat }) { a in
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Text(a.name).bold()
                            Text("会话 \(a.sessionFiles) 个\(a.latest.isEmpty ? "" : " · 最近 \(a.latest)")")
                                .foregroundColor(.secondary).font(.caption)
                            Spacer()
                            Toggle("", isOn: Binding(
                                get: { !model.disabledKeys.contains(a.id) },
                                set: { model.toggleAgent(a.id, $0) }))
                                .toggleStyle(.switch).disabled(!model.masterOn)
                        }
                        // 这个 AI 列表下面：只放开启后给它的新任务
                        let mine = model.records.filter { $0.agentKey == a.id }
                        if model.masterOn && mine.isEmpty {
                            Text("开启后暂无新任务").font(.caption)
                                .foregroundColor(.secondary).padding(.leading, 16)
                        }
                        ForEach(mine) { r in
                            VStack(alignment: .leading, spacing: 2) {
                                Text("[\(r.time)] \(r.headline)")
                                    .bold().textSelection(.enabled)
                                if !r.instruction.isEmpty {
                                    Text("指令：\(r.instruction)").font(.caption)
                                        .foregroundColor(.secondary).lineLimit(2)
                                }
                                if !r.output.isEmpty {
                                    Text("产出：\(r.output)").font(.caption).lineLimit(3)
                                }
                            }.padding(.leading, 16)
                        }
                    }
                }
            }
        }
        .padding(20)
        }
        .frame(minWidth: 620, minHeight: 560)
        .onAppear { model.start() }
    }
}

@main
struct DoneAuditApp: App {
    var body: some Scene {
        WindowGroup("DoneAudit") {
            ContentView()
        }
    }
}
