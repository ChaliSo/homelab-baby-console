import AppIntents
import Foundation

public struct TimeSinceLastCareIntent: AppIntent {
    public static var title: LocalizedStringResource = "Time Since Last Care"
    public static var description = IntentDescription("Ask how long it has been since the last feeding or diaper change.")
    public static var openAppWhenRun = false

    @Parameter(title: "Care Type", default: .feeding)
    public var careType: CareKindIntentValue

    public static var parameterSummary: some ParameterSummary {
        Summary("How long since last \(\.$careType)")
    }

    public init() {}

    @MainActor
    public func perform() async throws -> some IntentResult & ProvidesDialog {
        guard let event = try BabyCareStore.shared.latestEvent(kind: careType.modelValue) else {
            return .result(dialog: "No \(careType.modelValue.displayName.lowercased()) has been logged yet.")
        }

        let elapsed = IntentFormatting.duration(Date().timeIntervalSince(event.completedAt))
        return .result(dialog: "It has been \(elapsed) since the last \(careType.modelValue.displayName.lowercased()).")
    }
}
