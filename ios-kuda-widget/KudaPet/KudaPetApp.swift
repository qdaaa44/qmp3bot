import SwiftUI

@main
struct KudaPetApp: App {
    var body: some Scene {
        WindowGroup {
            KudaHomeView()
                .preferredColorScheme(.dark)
        }
    }
}
