import Foundation

enum IntentFormatting {
    static func duration(_ interval: TimeInterval) -> String {
        let seconds = Int(abs(interval).rounded())
        let hours = seconds / 3_600
        let minutes = (seconds % 3_600) / 60

        if hours > 0, minutes > 0 {
            return "\(hours) hour\(hours == 1 ? "" : "s") \(minutes) minute\(minutes == 1 ? "" : "s")"
        }

        if hours > 0 {
            return "\(hours) hour\(hours == 1 ? "" : "s")"
        }

        if minutes > 0 {
            return "\(minutes) minute\(minutes == 1 ? "" : "s")"
        }

        return "less than a minute"
    }
}
