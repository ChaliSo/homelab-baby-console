import AppIntents
import Foundation

public struct TimeUntilNextCareIntent: AppIntent {
    public static var title: LocalizedStringResource = "Time Until Next Care"
    public static var description = IntentDescription("Ask how long until the next feeding or diaper change.")
    public static var openAppWhenRun = false

    @Parameter(title: "Care Type", default: .feeding)
    public var careType: CareKindIntentValue

    public static var parameterSummary: some ParameterSummary {
        Summary("How long until next \(\.$careType)")
    }

    public init() {}

    @MainActor
    public func perform() async throws -> some IntentResult & ProvidesDialog {
        guard let event = try BabyCareStore.shared.latestEvent(kind: careType.modelValue) else {
            return .result(dialog: "No \(careType.modelValue.displayName.lowercased()) has been logged yet.")
        }

        let nextDue = CareSchedule.nextDueDate(after: event.completedAt, kind: careType.modelValue)
        let remaining = nextDue.timeIntervalSinceNow
        let duration = IntentFormatting.duration(remaining)

        if remaining >= 0 {
            return .result(dialog: "The next \(careType.modelValue.displayName.lowercased()) is due in \(duration).")
        }

        return .result(dialog: "The next \(careType.modelValue.displayName.lowercased()) is overdue by \(duration).")
    }
}
