import Foundation

public enum CareSchedule {
    public static let defaultFeedingInterval: TimeInterval = 3 * 60 * 60
    public static let defaultDiaperInterval: TimeInterval = 2 * 60 * 60

    public static func interval(for kind: CareEventKind) -> TimeInterval {
        switch kind {
        case .feeding:
            defaultFeedingInterval
        case .diaper:
            defaultDiaperInterval
        }
    }

    public static func nextDueDate(after date: Date, kind: CareEventKind) -> Date {
        date.addingTimeInterval(interval(for: kind))
    }
}
