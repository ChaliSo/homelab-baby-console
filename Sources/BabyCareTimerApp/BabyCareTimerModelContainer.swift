import SwiftData

public enum BabyCareTimerModelContainer {
    @MainActor
    public static func live() -> ModelContainer {
        BabyCareStore.shared.container
    }
}
