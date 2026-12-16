import SwiftUI

struct KudaHomeView: View {
    @State private var state = KudaPetStore.load()

    private let roomURL = URL(string: "https://raw.githubusercontent.com/qdaaa44/qmp3bot/main/miniapp/pet/room.png")!

    var body: some View {
        ZStack {
            Color(red: 0.08, green: 0.07, blue: 0.06).ignoresSafeArea()
            ScrollView {
                VStack(spacing: 18) {
                    VStack(alignment: .leading, spacing: 5) {
                        Text("Кьюда").font(.largeTitle.bold())
                        Text("Маленькая жизнь на твоём iPhone")
                            .foregroundStyle(.white.opacity(0.58))
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)

                    ZStack {
                        AsyncImage(url: roomURL) { phase in
                            if let image = phase.image {
                                image.resizable().scaledToFill()
                            } else {
                                Color(red: 0.18, green: 0.12, blue: 0.10)
                            }
                        }
                        .frame(height: 310)
                        .clipped()

                        VStack {
                            Spacer()
                            AsyncImage(url: KudaPetStore.spriteURL(for: state.mood)) { phase in
                                if let image = phase.image {
                                    image.resizable().scaledToFit()
                                } else {
                                    ProgressView().tint(.white)
                                }
                            }
                            .frame(height: 205)
                            Spacer(minLength: 0)
                        }
                    }
                    .frame(height: 310)
                    .clipShape(RoundedRectangle(cornerRadius: 24))
                    .overlay(alignment: .topLeading) {
                        Text(state.mood.uppercased())
                            .font(.caption.bold())
                            .padding(.horizontal, 12).padding(.vertical, 8)
                            .background(.black.opacity(0.55), in: Capsule())
                            .padding(12)
                    }

                    VStack(spacing: 12) {
                        meter("Сытость", value: 100 - state.hunger, icon: "fork.knife")
                        meter("Настроение", value: state.happiness, icon: "heart.fill")
                        meter("Энергия", value: state.energy, icon: "bolt.fill")
                    }
                    .padding(16)
                    .background(.white.opacity(0.06), in: RoundedRectangle(cornerRadius: 20))

                    LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 10) {
                        actionButton("Покормить", icon: "fork.knife", action: "feed")
                        actionButton("Поиграть", icon: "gamecontroller.fill", action: "play")
                        actionButton("Погулять", icon: "figure.walk", action: "walk")
                        actionButton("Уложить спать", icon: "moon.zzz.fill", action: "sleep")
                    }
                }
                .padding(18)
            }
        }
        .onAppear { refresh() }
    }

    private func meter(_ title: String, value: Double, icon: String) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Label(title, systemImage: icon)
                Spacer()
                Text("\(Int(value))%").monospacedDigit()
            }
            .font(.subheadline)
            ProgressView(value: max(0, min(100, value)), total: 100)
                .tint(Color(red: 0.72, green: 0.78, blue: 0.54))
        }
    }

    private func actionButton(_ title: String, icon: String, action: String) -> some View {
        Button {
            KudaPetStore.perform(action)
            refresh()
        } label: {
            Label(title, systemImage: icon)
                .font(.subheadline.weight(.semibold))
                .frame(maxWidth: .infinity, minHeight: 48)
                .background(.white.opacity(0.09), in: RoundedRectangle(cornerRadius: 14))
        }
        .buttonStyle(.plain)
    }

    private func refresh() {
        state = KudaPetStore.load()
    }
}
