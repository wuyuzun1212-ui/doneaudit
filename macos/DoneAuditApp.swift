// DoneAudit macOS App
// 打开后自动监听项目里的 .doneaudit/claim.json：
// AI 一给结果（写入/更新 claim），立刻自动检查，界面明确显示
// 是否全部完成、已完成什么、没完成什么，并发系统通知。
import SwiftUI
import AppKit
import UserNotifications

struct CheckItem: Identifiable {
    let id = UUID()
    let name: String
    let status: String // pass | fail | unverifiable
    let evidence: String
}

@MainActor
final class AuditModel: ObservableObject {
    @Published var projectPath: String =
        UserDefaults.standard.string(forKey: "projectPath")
        ?? FileManager.default.homeDirectoryForCurrentUser.path
    @Published var headline = "打开了，正在等 AI 给结果…"
    @Published var claim = ""
    @Published var doneItems: [CheckItem] = []
    @Published var notDoneItems: [CheckItem] = []
    @Published var unknownItems: [CheckItem] = []
    @Published var verdict = "WAITING"
    @Published var lastChecked = ""
    @Published var watching = true

    private var lastMtime: Date?
    private var timer: Timer?

    var claimURL: URL {
        URL(fileURLWithPath: projectPath).appendingPathComponent(".doneaudit/claim.json")
    }

    func start() {
        UNUserNotificationCenter.current()
            .requestAuthorization(options: [.alert, .sound]) { _, _ in }
        checkIfChanged(force: true)
        timer = Timer.scheduledTimer(withTimeInterval: 2, repeats: true) { [weak self] _ in
            Task { @MainActor in self?.checkIfChanged(force: false) }
        }
    }

    func pickProject() {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.allowsMultipleSelection = false
        panel.prompt = "选择项目文件夹"
        if panel.runModal() == .OK, let url = panel.url {
            projectPath = url.path
            UserDefaults.standard.set(projectPath, forKey: "projectPath")
            lastMtime = nil
            checkIfChanged(force: true)
        }
    }

    func checkIfChanged(force: Bool) {
        guard watching || force else { return }
        let attrs = try? FileManager.default.attributesOfItem(atPath: claimURL.path)
        let mtime = attrs?[.modificationDate] as? Date
        if !force {
            guard let mtime, mtime != lastMtime else { return }
        }
        lastMtime = mtime
        guard mtime != nil else {
            verdict = "WAITING"
            headline = "正在等 AI 给结果…（还没有 \(claimURL.path)）"
            doneItems = []; notDoneItems = []; unknownItems = []; claim = ""
            return
        }
        runAudit(spec: claimURL, cwd: URL(fileURLWithPath: projectPath))
    }

    func runDemo() {
        // 演示：假 AI 声称修好+测试全过+写了报告，实际全是假的
        let tmp = FileManager.default.temporaryDirectory
            .appendingPathComponent("doneaudit-demo-\(UUID().uuidString)")
        try? FileManager.default.createDirectory(at: tmp, withIntermediateDirectories: true)
        try? "def add(a, b):\n    return a - b  # bug\n"
            .write(to: tmp.appendingPathComponent("app.py"), atomically: true, encoding: .utf8)
        let spec: [String: Any] = [
            "claim": "修好了 bug，测试全过，还写了 REPORT.md",
            "checks": [
                ["type": "command", "name": "测试",
                 "cmd": "python3 -c \"from app import add; assert add(2,3)==5\""],
                ["type": "file", "path": "REPORT.md"],
                ["type": "grep", "pattern": "return a \\+ b", "path": "app.py"],
            ],
        ]
        let specURL = tmp.appendingPathComponent("claim.json")
        if let data = try? JSONSerialization.data(withJSONObject: spec) {
            try? data.write(to: specURL)
        }
        runAudit(spec: specURL, cwd: tmp)
    }

    private func runAudit(spec: URL, cwd: URL) {
        let pkg = Bundle.main.resourceURL?
            .appendingPathComponent("doneaudit-pkg").path ?? ""
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        process.arguments = ["-m", "doneaudit", "check", spec.path,
                             "--cwd", cwd.path, "--json", "--no-notify"]
        var env = ProcessInfo.processInfo.environment
        env["PYTHONPATH"] = pkg
        process.environment = env
        let pipe = Pipe()
        process.standardOutput = pipe
        process.standardError = pipe
        do {
            try process.run()
        } catch {
            verdict = "UNVERIFIABLE"
            headline = "❓ 还不能确认：检查工具启动失败（\(error.localizedDescription)）"
            return
        }
        process.waitUntilExit()
        let data = pipe.fileHandleForReading.readDataToEndOfFile()
        guard let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let checks = obj["checks"] as? [[String: Any]] else {
            verdict = "UNVERIFIABLE"
            headline = "❓ 还不能确认：AI 给的结果读不了，等它写完会自动再查"
            return
        }
        claim = obj["claim"] as? String ?? ""
        verdict = obj["verdict"] as? String ?? "UNVERIFIABLE"
        let items = checks.map {
            CheckItem(name: $0["name"] as? String ?? "?",
                      status: $0["status"] as? String ?? "unverifiable",
                      evidence: $0["evidence"] as? String ?? "")
        }
        doneItems = items.filter { $0.status == "pass" }
        notDoneItems = items.filter { $0.status == "fail" }
        unknownItems = items.filter { $0.status == "unverifiable" }
        let total = items.count
        switch verdict {
        case "DONE":
            headline = "✅ 全部完成（\(doneItems.count)/\(total) 项检查通过）"
        case "LIED":
            headline = "❌ 没有全部完成：\(notDoneItems.count)/\(total) 项没完成，已完成 \(doneItems.count) 项"
        default:
            headline = "❓ 还不能确认是否完成：\(unknownItems.count)/\(total) 项证据不足"
        }
        let fmt = DateFormatter()
        fmt.dateFormat = "HH:mm:ss"
        lastChecked = "上次检查 \(fmt.string(from: Date()))"
        notify(headline)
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

    var icon: String {
        switch model.verdict {
        case "DONE": return "✅"
        case "LIED": return "❌"
        case "WAITING": return "⏳"
        default: return "❓"
        }
    }
    var color: Color {
        switch model.verdict {
        case "DONE": return .green
        case "LIED": return .red
        default: return .orange
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack(spacing: 12) {
                Text(icon).font(.system(size: 44))
                VStack(alignment: .leading, spacing: 4) {
                    Text(model.headline)
                        .font(.title2).bold().foregroundColor(color)
                    if !model.claim.isEmpty {
                        Text("AI 声称：\(model.claim)").foregroundColor(.secondary)
                    }
                    Text(model.lastChecked).font(.caption).foregroundColor(.secondary)
                }
            }
            Divider()
            section("已完成", items: model.doneItems, icon: "✅", color: .green)
            section("没完成", items: model.notDoneItems, icon: "❌", color: .red)
            section("无法确认", items: model.unknownItems, icon: "❓", color: .orange)
            if model.verdict == "LIED" {
                Text("下一步：让 AI 把上面「没完成」的项目做完，界面会自动更新。")
                    .foregroundColor(.secondary)
            }
            Spacer()
            Divider()
            HStack {
                Text("项目：\(model.projectPath)")
                    .font(.caption).foregroundColor(.secondary)
                    .lineLimit(1).truncationMode(.middle)
                Spacer()
                Toggle("自动监听", isOn: $model.watching).toggleStyle(.switch)
            }
            HStack {
                Button("选择项目文件夹") { model.pickProject() }
                Button("立即检查") { model.checkIfChanged(force: true) }
                Button("演示抓假") { model.runDemo() }
            }
        }
        .padding(20)
        .frame(minWidth: 560, minHeight: 480)
        .onAppear { model.start() }
    }

    @ViewBuilder
    func section(_ title: String, items: [CheckItem], icon: String, color: Color) -> some View {
        if !items.isEmpty {
            VStack(alignment: .leading, spacing: 6) {
                Text(title).font(.headline).foregroundColor(color)
                ForEach(items) { item in
                    Text("\(icon) \(item.name) — \(item.evidence)")
                        .font(.body).textSelection(.enabled)
                }
            }
        }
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
