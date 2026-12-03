import Foundation
import SwiftData

@MainActor
public final class BabyCareStore {
    public static let shared = BabyCareStore()

    public let container: ModelContainer

    public init(inMemory: Bool = false) {
        let schema = Schema([
            Baby.self,
            CareEvent.self,
        ])
        let configuration = ModelConfiguration(schema: schema, isStoredInMemoryOnly: inMemory)

        do {
            container = try ModelContainer(for: schema, configurations: [configuration])
        } catch {
            fatalError("Unable to create BabyCareTimer model container: \(error)")
        }
    }

    public var context: ModelContext {
        container.mainContext
    }

    public func defaultBaby() throws -> Baby {
        var descriptor = FetchDescriptor<Baby>(
            sortBy: [SortDescriptor(\.createdAt)]
        )
        descriptor.fetchLimit = 1

        if let baby = try context.fetch(descriptor).first {
            return baby
        }

        let baby = Baby(name: "Baby")
        context.insert(baby)
        try context.save()
        return baby
    }

    @discardableResult
    public func logFeeding(
        method: FeedingMethod = .bottle,
        amountMilliliters: Int? = nil,
        note: String? = nil,
        source: CareEventSource = .app,
        at date: Date = Date()
    ) throws -> CareEvent {
        let event = CareEvent(
            kind: .feeding,
            baby: try defaultBaby(),
            startAt: date,
            endAt: date,
            note: note,
            source: source,
            feedingMethod: method,
            bottleAmountMilliliters: amountMilliliters
        )
        context.insert(event)
        try context.save()
        return event
    }

    @discardableResult
    public func logDiaper(
        diaperKind: DiaperKind = .wet,
        note: String? = nil,
        source: CareEventSource = .app,
        at date: Date = Date()
    ) throws -> CareEvent {
        let event = CareEvent(
            kind: .diaper,
            baby: try defaultBaby(),
            startAt: date,
            endAt: date,
            note: note,
            source: source,
            diaperKind: diaperKind
        )
        context.insert(event)
        try context.save()
        return event
    }

    public func latestEvent(kind: CareEventKind) throws -> CareEvent? {
        let kindRawValue = kind.rawValue
        var descriptor = FetchDescriptor<CareEvent>(
            predicate: #Predicate { event in
                event.kindRawValue == kindRawValue
            },
            sortBy: [SortDescriptor(\.startAt, order: .reverse)]
        )
        descriptor.fetchLimit = 1
        return try context.fetch(descriptor).first
    }
}
