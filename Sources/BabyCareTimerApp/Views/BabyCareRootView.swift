import SwiftData
import SwiftUI

public struct BabyCareRootView: View {
    @Environment(\.modelContext) private var modelContext

    @Query(sort: \CareEvent.startAt, order: .reverse)
    private var events: [CareEvent]

    public init() {}

    public var body: some View {
        NavigationStack {
            List {
                Section("Quick Log") {
                    Button("Log Bottle Feeding") {
                        logFeeding()
                    }

                    Button("Log Wet Diaper") {
                        logDiaper()
                    }
                }

                Section("Status") {
                    statusRow(kind: .feeding)
                    statusRow(kind: .diaper)
                }

                Section("Recent Events") {
                    ForEach(events.prefix(20)) { event in
                        VStack(alignment: .leading, spacing: 4) {
                            Text(event.kind.displayName)
                                .font(.headline)
                            Text(event.completedAt, style: .relative)
                                .foregroundStyle(.secondary)
                        }
                    }
                }
            }
            .navigationTitle("Baby Timer")
        }
    }

    private func statusRow(kind: CareEventKind) -> some View {
        let latest = events.first { $0.kind == kind }

        return HStack {
            Text(kind.displayName)
            Spacer()
            if let latest {
                Text(latest.completedAt, style: .relative)
                    .foregroundStyle(.secondary)
            } else {
                Text("Not logged")
                    .foregroundStyle(.secondary)
            }
        }
    }

    private func logFeeding() {
        let event = CareEvent(
            kind: .feeding,
            startAt: Date(),
            endAt: Date(),
            source: .app,
            feedingMethod: .bottle
        )
        modelContext.insert(event)
        try? modelContext.save()
    }

    private func logDiaper() {
        let event = CareEvent(
            kind: .diaper,
            startAt: Date(),
            endAt: Date(),
            source: .app,
            diaperKind: .wet
        )
        modelContext.insert(event)
        try? modelContext.save()
    }
}
