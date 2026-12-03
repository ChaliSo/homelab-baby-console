import Testing
@testable import BabyCareTimerApp

struct CareScheduleTests {
    @Test func feedingDefaultsToThreeHours() {
        #expect(CareSchedule.interval(for: .feeding) == 10_800)
    }

    @Test func diaperDefaultsToTwoHours() {
        #expect(CareSchedule.interval(for: .diaper) == 7_200)
    }

    @Test func nextDueDateAddsConfiguredInterval() {
        let start = Date(timeIntervalSince1970: 1_000)
        #expect(CareSchedule.nextDueDate(after: start, kind: .feeding) == Date(timeIntervalSince1970: 11_800))
    }
}
