import AppIntents
import Foundation

public struct LogFeedingIntent: AppIntent {
    public static var title: LocalizedStringResource = "Log Feeding"
    public static var description = IntentDescription("Log a baby feeding event.")
    public static var openAppWhenRun = false

    @Parameter(title: "Method", default: .bottle)
    public var method: FeedingMethodIntentValue

    @Parameter(title: "Bottle Amount", description: "Bottle amount in milliliters.")
    public var amountMilliliters: Int?

    @Parameter(title: "Note")
    public var note: String?

    public static var parameterSummary: some ParameterSummary {
        Summary("Log \(\.$method) feeding")
    }

    public init() {}

    @MainActor
    public func perform() async throws -> some IntentResult & ProvidesDialog {
        let event = try BabyCareStore.shared.logFeeding(
            method: method.modelValue,
            amountMilliliters: amountMilliliters,
            note: note,
            source: .siri
        )
        let nextDue = CareSchedule.nextDueDate(after: event.completedAt, kind: .feeding)
        let untilNext = IntentFormatting.duration(nextDue.timeIntervalSinceNow)

        return .result(dialog: "Feeding logged. Next feeding is due in \(untilNext).")
    }
}
