import Foundation

public enum CareEventKind: String, Codable, CaseIterable, Identifiable, Sendable {
    case feeding
    case diaper

    public var id: String { rawValue }

    public var displayName: String {
        switch self {
        case .feeding:
            "Feeding"
        case .diaper:
            "Diaper"
        }
    }
}

public enum FeedingMethod: String, Codable, CaseIterable, Identifiable, Sendable {
    case breast
    case bottle
    case solids

    public var id: String { rawValue }
}

public enum DiaperKind: String, Codable, CaseIterable, Identifiable, Sendable {
    case wet
    case dirty
    case both
    case dry

    public var id: String { rawValue }
}

public enum CareEventSource: String, Codable, CaseIterable, Sendable {
    case app
    case siri
    case shortcut
    case widget
    case nfc
    case automation
}
