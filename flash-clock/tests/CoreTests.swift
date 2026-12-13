import Foundation

@main
struct CoreTests {
    static func near(_ a: Double, _ b: Double) {
        precondition(abs(a - b) < 0.00001, "\(a) differs from \(b)")
    }

    static func main() {
        let unix = 1_797_142_019.0
        // Symmetric 10 ms links and 5 ms of server processing.
        let sample = Sample(sent: 10, received: 10.025, serverIn: unix + 0.010,
                            serverOut: unix + 0.015, wall: unix)!
        near(sample.origin, unix - 10)
        near(sample.delay, 0.020)
        for base in [unix, 2_200_000_000.0] {
            let request = NTP.request(base)
            var reply = [UInt8](repeating: 0, count: 48)
            reply[0] = 0x24
            reply[1] = 2
            reply[24..<32] = request[40..<48]
            reply[32..<40] = NTP.timestamp(base + 0.010)[...]
            reply[40..<48] = NTP.timestamp(base + 0.015)[...]
            func decode(_ packet: [UInt8]) -> Sample? {
                NTP.sample(packet, request: request, sent: 10, received: 10.025, wall: base)
            }
            near(decode(reply)!.origin, base - 10)
            precondition(decode([]) == nil)
            for (field, invalid) in [(0, 0xe4), (0, 0x23), (1, 0), (1, 16), (24, 0)] {
                var bad = reply
                bad[field] = UInt8(invalid)
                precondition(decode(bad) == nil)
            }
        }
        let date = Date(timeIntervalSince1970: unix)
        let body = Data(#"{"data":{"t":"1797142019435"}}"#.utf8)
        near(WebStamp.parse(.taobao, data: body, requestID: nil, date: date, age: "0")!, unix + 0.435)
        let id = "12345-234-1797142019435"
        near(WebStamp.parse(.jd, data: Data(), requestID: id, date: date, age: nil)!, unix + 0.435)
        precondition(WebStamp.parse(.jd, data: body, requestID: "invalid", date: date, age: nil) == nil)
        precondition(WebStamp.parse(.jd, data: body, requestID: id, date: date, age: "2") == nil)
        precondition(WebStamp.parse(.taobao, data: body, requestID: nil,
                                    date: date.addingTimeInterval(9), age: nil) == nil)
        func reading(_ drift: Double, _ delay: Double) -> Sample {
            let remote = unix + drift + delay / 2
            return Sample(sent: 10, received: 10 + delay, serverIn: remote, serverOut: remote, wall: unix)!
        }
        let outlier = reading(2, 0.001)
        precondition(Sample.estimate([sample, outlier]) == nil)
        precondition(Sample.estimate([sample, reading(0, 0.7)]) == nil)
        precondition(Sample.estimate([sample, sample, outlier, outlier]) == nil)
        near(Sample.estimate([sample, reading(0.005, 0.03), outlier])!.origin, sample.origin)
        near(Sample.estimate([sample, reading(-0.012, 0.03), reading(0.005, 0.02)])!.origin, sample.origin)

        var clock = ClockState()
        precondition(clock.time(at: 10) == nil)
        clock.finishSync(sample, at: 10)
        near(clock.time(at: 70)!, unix + 60)
        clock.finishSync(reading(-0.05, 0.02), at: 70)
        near(clock.time(at: 70)!, unix + 60)
        near(clock.time(at: 71)!, unix + 60.975)
        near(clock.time(at: 72)!, unix + 61.95)
        // A failed request does not reset the time base or postpone staleness.
        near(clock.nextSync, 130)
        clock.finishSync(nil, at: 130)
        near(clock.nextSync, 190)
        precondition(clock.signal(at: 189.999) == .retrying)
        precondition(clock.signal(at: 190) == .stale)
        near(clock.time(at: 190)!, unix + 179.95)
        clock.finishSync(nil, at: 190)
        near(clock.time(at: 3610)!, unix + 3599.95)
        precondition(clock.signal(at: 3610) == .stale)
        clock.finishSync(reading(-0.35, 0.02), at: 3610)
        precondition(clock.signal(at: 3610) == .synced)
        near(clock.time(at: 3610)!, unix + 3599.95)
        near(clock.time(at: 3612)!, unix + 3601.65)
        precondition(clock.time(at: 50) == nil)
        var empty = ClockState()
        empty.finishSync(nil, at: 10)
        precondition(empty.time(at: 11) == nil && empty.signal(at: 11) == .stale)
        near(empty.nextSync, 70)
    }
}
