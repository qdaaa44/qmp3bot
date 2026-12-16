import Foundation
import WidgetKit

struct KudaPetState: Codable {
    var hunger: Double = 40
    var happiness: Double = 70
    var energy: Double = 80
    var mood: String = "idle"
    var lastUpdated: Date = .now

    mutating func applyElapsedTime(now: Date = .now) {
        let hours = max(0, now.timeIntervalSince(lastUpdated) / 3600)
        hunger = min(100, hunger + hours * 6)
        happiness = max(0, happiness - hours * 3)
        energy = max(0, energy - hours * 4)
        lastUpdated = now
        refreshMood()
    }

    mutating func refreshMood() {
        if energy < 15 { mood = "sleep" }
        else if hunger > 85 || happiness < 25 { mood = "angry" }
        else if happiness > 82 { mood = "happy" }
        else { mood = "idle" }
    }
}

enum KudaPetStore {
    static let groupID = "group.com.qmp3.kudapet"
    private static let key = "kuda.pet.state"

    static func load() -> KudaPetState {
        let defaults = UserDefaults(suiteName: groupID) ?? .standard
        guard let data = defaults.data(forKey: key),
              var state = try? JSONDecoder().decode(KudaPetState.self, from: data) else {
            return KudaPetState()
        }
        state.applyElapsedTime()
        return state
    }

    static func save(_ state: KudaPetState) {
        let defaults = UserDefaults(suiteName: groupID) ?? .standard
        guard let data = try? JSONEncoder().encode(state) else { return }
        defaults.set(data, forKey: key)
        WidgetCenter.shared.reloadAllTimelines()
    }

    static func perform(_ action: String) {
        var state = load()
        switch action {
        case "feed":
            state.hunger = max(0, state.hunger - 30)
            state.happiness = min(100, state.happiness + 8)
            state.mood = "happy"
        case "play":
            state.happiness = min(100, state.happiness + 16)
            state.energy = max(0, state.energy - 12)
            state.mood = "jump"
        case "sleep":
            state.energy = min(100, state.energy + 35)
            state.mood = "sleep"
        case "walk":
            state.energy = max(0, state.energy - 5)
            state.happiness = min(100, state.happiness + 4)
            state.mood = "walk"
        default:
            break
        }
        state.lastUpdated = .now
        save(state)
    }

    static func spriteName(for mood: String) -> String {
        switch mood {
        case "sleep": return "sleep"
        case "angry": return "angry"
        case "happy", "jump": return mood == "jump" ? "jump" : "happy"
        case "walk": return "walk"
        default: return "idle"
        }
    }

    static func spriteURL(for mood: String) -> URL {
        let name = spriteName(for: mood)
        return URL(string: "https://raw.githubusercontent.com/qdaaa44/qmp3bot/main/miniapp/pet/\(name).png")!
    }
}
