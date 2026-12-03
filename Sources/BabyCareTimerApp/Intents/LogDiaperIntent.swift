import AppIntents
import Foundation

public struct LogDiaperIntent: AppIntent {
    public static var title: LocalizedStringResource = "Log Diaper"
    public static var description = IntentDescription("Log a baby diaper change.")
    public static var openAppWhenRun = false

    @Parameter(title: "Type", default: .wet)
    public var diaperKind: DiaperKindIntentValue

    @Parameter(title: "Note")
    public var note: String?

    public static var parameterSummary: some ParameterSummary {
        Summary("Log \(\.$diaperKind) diaper")
    }

    public init() {}

    @MainActor
    public func perform() async throws -> some IntentResult & ProvidesDialog {
        let event = try BabyCareStore.shared.logDiaper(
            diaperKind: diaperKind.modelValue,
            note: note,
            source: .siri
        )
        let nextDue = CareSchedule.nextDueDate(after: event.completedAt, kind: .diaper)
        let untilNext = IntentFormatting.duration(nextDue.timeIntervalSinceNow)

        return .result(dialog: "Diaper logged. Next change is due in \(untilNext).")
    }
}
