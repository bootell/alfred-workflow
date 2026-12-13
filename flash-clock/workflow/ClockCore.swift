import Foundation

enum Source: String, CaseIterable {
    case local, beijing, taobao, jd

    var title: String {
        switch self {
        case .local: return "本机时间"
        case .beijing: return "北京时间"
        case .taobao: return "淘宝时间"
        case .jd: return "京东时间"
        }
    }
}

// All times are in seconds. Map monotonic uptime directly to Unix time to
// keep a later wall-clock adjustment from moving a calibrated clock.
struct Sample {
    let origin: Double
    let delay: Double

    init?(sent: Double, received: Double, serverIn: Double, serverOut: Double,
          wall: Double) {
        let processing = serverOut - serverIn
        let network = received - sent - processing
        guard received > sent, processing >= 0, network >= -0.001,
              received - sent < 0.8, abs(serverOut - wall) < 300 else { return nil }
        origin = ((serverIn - sent) + (serverOut - received)) / 2
        delay = max(network, 0)
    }

    // Require independent, mutually consistent readings. A delayed handshake
    // or a single outlier must not set the clock.
    static func estimate(_ samples: [Sample]) -> Sample? {
        let ordered = samples.filter { $0.delay < 0.4 }.sorted { $0.origin < $1.origin }
        // Find a majority within 50 ms. Reject a split vote instead of
        // arbitrarily trusting one of two equally convincing clocks.
        let groups = ordered.map { first in
            ordered.filter { $0.origin >= first.origin && $0.origin - first.origin <= 0.050 }
        }
        guard let cluster = groups.max(by: { $0.count < $1.count }),
              cluster.count >= 2, cluster.count * 2 > ordered.count else { return nil }
        let fastest = cluster.sorted { $0.delay < $1.delay }.prefix(3)
        return fastest.count == 3 ? fastest.sorted { $0.origin < $1.origin }[1] : fastest.first
    }
}

enum WebStamp {
    static func parse(_ source: Source, data: Data, requestID: String?,
                      date: Date?, age: String?) -> Double? {
        guard age == nil || age == "0", let date else { return nil }
        let raw: String?
        switch source {
        case .taobao:
            let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any]
            raw = (json?["data"] as? [String: Any])?["t"] as? String
        case .jd:
            // JD's gateway currently appends a Unix millisecond stamp to its
            // request ID. This is an estimate, not a documented time service.
            guard let parts = requestID?.split(separator: "-"), parts.count == 3 else { return nil }
            raw = String(parts[2])
        default: return nil
        }
        guard let text = raw, text.count == 13, let ms = Int64(text),
              abs(Double(ms / 1000) - date.timeIntervalSince1970) <= 1 else { return nil }
        return Double(ms) / 1000
    }
}

enum NTP {
    static let epoch = 2_208_988_800.0

    static func timestamp(_ unix: Double) -> [UInt8] {
        let seconds = UInt32(truncatingIfNeeded: Int64(unix) + Int64(epoch))
        let fraction = UInt32((unix - floor(unix)) * 4_294_967_296)
        return [seconds, fraction].flatMap { word in
            [24, 16, 8, 0].map { UInt8(truncatingIfNeeded: word >> $0) }
        }
    }

    static func request(_ wall: Double) -> [UInt8] {
        [0x23] + Array(repeating: 0, count: 39) + timestamp(wall)
    }

    static func sample(_ bytes: [UInt8], request: [UInt8], sent: Double,
                       received: Double, wall: Double) -> Sample? {
        guard bytes.count >= 48, request.count >= 48, bytes[0] >> 6 != 3, bytes[0] & 7 == 4,
              (3...4).contains((bytes[0] >> 3) & 7), (1...15).contains(bytes[1]),
              bytes[32..<40].contains(where: { $0 != 0 }),
              bytes[40..<48].contains(where: { $0 != 0 }),
              bytes[24..<32] == request[40..<48] else { return nil }
        func time(_ index: Int) -> Double {
            let value = bytes[index..<index+8].reduce(UInt64(0)) { ($0 << 8) | UInt64($1) }
            let seconds = Double(value) / 4_294_967_296 - epoch
            // Unfold the 32-bit seconds field into the nearest NTP era.
            return seconds + ((wall - seconds) / 4_294_967_296).rounded() * 4_294_967_296
        }
        return Sample(sent: sent, received: received, serverIn: time(32),
                      serverOut: time(40), wall: wall)
    }
}

struct ClockState {
    enum Signal { case synced, retrying, stale }

    private(set) var sample: Sample?
    private(set) var nextSync = 0.0
    private var syncedAt = 0.0
    private var lastAttemptFailed = false
    private var correction = 0.0

    // Age affects only the indicator. Never expire an established time base.
    func signal(at now: Double) -> Signal {
        guard sample != nil, now - syncedAt < 120 else { return .stale }
        return lastAttemptFailed ? .retrying : .synced
    }

    func time(at now: Double) -> Double? {
        guard let sample, now >= syncedAt else { return nil }
        // Blend corrections over at least two seconds. Limit the change in
        // rate even after a long outage so the digits never run backwards.
        let duration = max(2, abs(correction) * 2)
        return now + sample.origin + correction * max(0, 1 - (now - syncedAt) / duration)
    }

    mutating func finishSync(_ result: Sample?, at now: Double) {
        nextSync = now + 60
        lastAttemptFailed = result == nil
        guard let new = result else { return }
        let target = now + new.origin
        correction = (time(at: now) ?? target) - target
        syncedAt = now
        sample = new
    }
}
