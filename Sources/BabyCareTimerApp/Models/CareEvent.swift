import Foundation
import SwiftData

@Model
public final class CareEvent {
    @Attribute(.unique) public var id: UUID
    public var kindRawValue: String
    public var startAt: Date
    public var endAt: Date?
    public var note: String?
    public var sourceRawValue: String
    public var createdAt: Date

    public var feedingMethodRawValue: String?
    public var bottleAmountMilliliters: Int?
    public var diaperKindRawValue: String?

    public var baby: Baby?

    public init(
        id: UUID = UUID(),
        kind: CareEventKind,
        baby: Baby? = nil,
        startAt: Date = Date(),
        endAt: Date? = nil,
        note: String? = nil,
        source: CareEventSource = .app,
        feedingMethod: FeedingMethod? = nil,
        bottleAmountMilliliters: Int? = nil,
        diaperKind: DiaperKind? = nil,
        createdAt: Date = Date()
    ) {
        self.id = id
        self.kindRawValue = kind.rawValue
        self.baby = baby
        self.startAt = startAt
        self.endAt = endAt
        self.note = note
        self.sourceRawValue = source.rawValue
        self.feedingMethodRawValue = feedingMethod?.rawValue
        self.bottleAmountMilliliters = bottleAmountMilliliters
        self.diaperKindRawValue = diaperKind?.rawValue
        self.createdAt = createdAt
    }

    public var kind: CareEventKind {
        get { CareEventKind(rawValue: kindRawValue) ?? .feeding }
        set { kindRawValue = newValue.rawValue }
    }

    public var source: CareEventSource {
        get { CareEventSource(rawValue: sourceRawValue) ?? .app }
        set { sourceRawValue = newValue.rawValue }
    }

    public var feedingMethod: FeedingMethod? {
        get { feedingMethodRawValue.flatMap(FeedingMethod.init(rawValue:)) }
        set { feedingMethodRawValue = newValue?.rawValue }
    }

    public var diaperKind: DiaperKind? {
        get { diaperKindRawValue.flatMap(DiaperKind.init(rawValue:)) }
        set { diaperKindRawValue = newValue?.rawValue }
    }

    public var completedAt: Date {
        endAt ?? startAt
    }
}
