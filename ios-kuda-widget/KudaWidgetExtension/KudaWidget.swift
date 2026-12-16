import AppIntents
import Foundation
import UIKit
import SwiftUI
import WidgetKit

struct KudaWidgetEntry: TimelineEntry {
    let date: Date
    let state: KudaPetState
    let imageData: Data?
}

struct KudaWidgetProvider: TimelineProvider {
    func placeholder(in context: Context) -> KudaWidgetEntry {
        KudaWidgetEntry(date: .now, state: KudaPetState(), imageData: nil)
    }

    func getSnapshot(in context: Context, completion: @escaping (KudaWidgetEntry) -> Void) {
        let state = KudaPetStore.load()
        completion(KudaWidgetEntry(date: .now, state: state, imageData: nil))
    }

    func getTimeline(in context: Context, completion: @escaping (Timeline<KudaWidgetEntry>) -> Void) {
        Task {
            let state = KudaPetStore.load()
            let data = try? await URLSession.shared.data(from: KudaPetStore.spriteURL(for: state.mood)).0
            let entry = KudaWidgetEntry(date: .now, state: state, imageData: data)
            completion(Timeline(entries: [entry], policy: .after(Date().addingTimeInterval(30 * 60))))
        }
    }
}

struct KudaWidgetView: View {
    let entry: KudaWidgetEntry
    @Environment(\.widgetFamily) private var family

    var body: some View {
        if family == .systemSmall {
            VStack(spacing: 3) {
                petImage
                    .frame(maxHeight: 92)
                Text("Кьюда")
                    .font(.headline)
                Text(status)
                    .font(.caption2)
                    .foregroundStyle(.secondary)
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .containerBackground(Color(red: 0.10, green: 0.09, blue: 0.08), for: .widget)
        } else {
            HStack(spacing: 10) {
                VStack(spacing: 4) {
                    petImage.frame(width: 104, height: 112)
                    Text("Кьюда").font(.headline)
                    Text(status).font(.caption2).foregroundStyle(.secondary)
                }
                VStack(spacing: 8) {
                    Button(intent: FeedKudaIntent()) {
                        Label("Покормить", systemImage: "fork.knife")
                            .frame(maxWidth: .infinity)
                    }
                    Button(intent: PlayKudaIntent()) {
                        Label("Поиграть", systemImage: "gamecontroller.fill")
                            .frame(maxWidth: .infinity)
                    }
                    Button(intent: SleepKudaIntent()) {
                        Label("Спать", systemImage: "moon.zzz.fill")
                            .frame(maxWidth: .infinity)
                    }
                }
                .buttonStyle(.bordered)
                .tint(Color(red: 0.72, green: 0.78, blue: 0.54))
                .font(.caption)
            }
            .padding(4)
            .containerBackground(Color(red: 0.10, green: 0.09, blue: 0.08), for: .widget)
        }
    }

    @ViewBuilder private var petImage: some View {
        if let data = entry.imageData, let image = UIImage(data: data) {
            Image(uiImage: image).resizable().scaledToFit()
        } else {
            Image(systemName: "pawprint.fill").resizable().scaledToFit()
                .padding(24).foregroundStyle(.white.opacity(0.7))
        }
    }

    private var status: String {
        if entry.state.mood == "sleep" { return "Спит zZ" }
        if entry.state.hunger > 75 { return "Проголодался" }
        if entry.state.energy < 25 { return "Устал" }
        return "В настроении"
    }
}

struct FeedKudaIntent: AppIntent {
    static var title: LocalizedStringResource = "Покормить Кьюду"
    static var openAppWhenRun = false
    func perform() async throws -> some IntentResult {
        KudaPetStore.perform("feed")
        return .result()
    }
}

struct PlayKudaIntent: AppIntent {
    static var title: LocalizedStringResource = "Поиграть с Кьюдой"
    static var openAppWhenRun = false
    func perform() async throws -> some IntentResult {
        KudaPetStore.perform("play")
        return .result()
    }
}

struct SleepKudaIntent: AppIntent {
    static var title: LocalizedStringResource = "Уложить Кьюду спать"
    static var openAppWhenRun = false
    func perform() async throws -> some IntentResult {
        KudaPetStore.perform("sleep")
        return .result()
    }
}

struct KudaPetWidget: Widget {
    let kind = "KudaPetWidget"

    var body: some WidgetConfiguration {
        StaticConfiguration(kind: kind, provider: KudaWidgetProvider()) { entry in
            KudaWidgetView(entry: entry)
        }
        .configurationDisplayName("Кьюда")
        .description("Питомец Q.mp3: корми, играй и укладывай спать.")
        .supportedFamilies([.systemSmall, .systemMedium])
    }
}

@main
struct KudaWidgetBundle: WidgetBundle {
    var body: some Widget {
        KudaPetWidget()
    }
}
