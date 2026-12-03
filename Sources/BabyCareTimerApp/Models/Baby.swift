import Foundation
import SwiftData

@Model
public final class Baby {
    @Attribute(.unique) public var id: UUID
    public var name: String
    public var birthDate: Date?
    public var createdAt: Date

    @Relationship(deleteRule: .cascade, inverse: \CareEvent.baby)
    public var events: [CareEvent]

    public init(
        id: UUID = UUID(),
        name: String,
        birthDate: Date? = nil,
        createdAt: Date = Date(),
        events: [CareEvent] = []
    ) {
        self.id = id
        self.name = name
        self.birthDate = birthDate
        self.createdAt = createdAt
        self.events = events
    }
}
