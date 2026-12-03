import AppIntents

public struct BabyCareShortcuts: AppShortcutsProvider {
    public static var appShortcuts: [AppShortcut] {
        AppShortcut(
            intent: LogFeedingIntent(),
            phrases: [
                "Log feeding in \(.applicationName)",
                "Log baby feeding in \(.applicationName)",
                "Baby ate in \(.applicationName)",
            ],
            shortTitle: "Log Feeding",
            systemImageName: "clock.badge.checkmark"
        )

        AppShortcut(
            intent: LogDiaperIntent(),
            phrases: [
                "Log diaper in \(.applicationName)",
                "Log baby diaper in \(.applicationName)",
                "Baby diaper changed in \(.applicationName)",
            ],
            shortTitle: "Log Diaper",
            systemImageName: "checklist"
        )

        AppShortcut(
            intent: TimeSinceLastCareIntent(),
            phrases: [
                "How long since last feeding in \(.applicationName)",
                "How long since baby ate in \(.applicationName)",
                "How long since last diaper in \(.applicationName)",
            ],
            shortTitle: "Time Since",
            systemImageName: "clock.arrow.circlepath"
        )

        AppShortcut(
            intent: TimeUntilNextCareIntent(),
            phrases: [
                "How long until next feeding in \(.applicationName)",
                "When should baby eat in \(.applicationName)",
                "How long until next diaper in \(.applicationName)",
            ],
            shortTitle: "Time Until",
            systemImageName: "timer"
        )
    }
}
