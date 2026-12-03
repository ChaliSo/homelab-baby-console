import AppIntents
import Foundation

public enum CareKindIntentValue: String, AppEnum, Sendable {
    case feeding
    case diaper

    public static var typeDisplayRepresentation = TypeDisplayRepresentation(name: "Care Type")

    public static var caseDisplayRepresentations: [CareKindIntentValue: DisplayRepresentation] = [
        .feeding: "Feeding",
        .diaper: "Diaper",
    ]

    var modelValue: CareEventKind {
        switch self {
        case .feeding:
            .feeding
        case .diaper:
            .diaper
        }
    }
}

public enum FeedingMethodIntentValue: String, AppEnum, Sendable {
    case breast
    case bottle
    case solids

    public static var typeDisplayRepresentation = TypeDisplayRepresentation(name: "Feeding Method")

    public static var caseDisplayRepresentations: [FeedingMethodIntentValue: DisplayRepresentation] = [
        .breast: "Breast",
        .bottle: "Bottle",
        .solids: "Solids",
    ]

    var modelValue: FeedingMethod {
        switch self {
        case .breast:
            .breast
        case .bottle:
            .bottle
        case .solids:
            .solids
        }
    }
}

public enum DiaperKindIntentValue: String, AppEnum, Sendable {
    case wet
    case dirty
    case both
    case dry

    public static var typeDisplayRepresentation = TypeDisplayRepresentation(name: "Diaper Type")

    public static var caseDisplayRepresentations: [DiaperKindIntentValue: DisplayRepresentation] = [
        .wet: "Wet",
        .dirty: "Dirty",
        .both: "Wet and Dirty",
        .dry: "Dry",
    ]

    var modelValue: DiaperKind {
        switch self {
        case .wet:
            .wet
        case .dirty:
            .dirty
        case .both:
            .both
        case .dry:
            .dry
        }
    }
}
