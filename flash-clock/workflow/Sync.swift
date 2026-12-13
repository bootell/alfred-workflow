import Foundation
import Darwin

// Unlike systemUptime, this clock includes time spent asleep.
private let secondsPerTick: Double = {
    var base = mach_timebase_info_data_t()
    mach_timebase_info(&base)
    return Double(base.numer) / Double(base.denom) / 1e9
}()

func uptime() -> Double { Double(mach_continuous_time()) * secondsPerTick }

enum Sync {
    static func fetch(_ source: Source) async -> Sample? {
        switch source {
        case .local: return nil
        case .beijing:
            return await withTaskGroup(of: Sample?.self) { group in
                for host in ["ntp2.nim.ac.cn", "ntp1.nim.ac.cn", "ntp.aliyun.com"] {
                    group.addTask { ntp(host) }
                }
                var samples: [Sample] = []
                for await sample in group {
                    if let sample { samples.append(sample) }
                }
                return Sample.estimate(samples)
            }
        case .taobao, .jd:
            return await web(source)
        }
    }

    // Connect the datagram socket to restrict replies to the chosen peer.
    private static func ntp(_ host: String) -> Sample? {
        var hints = addrinfo()
        hints.ai_socktype = SOCK_DGRAM
        hints.ai_family = AF_INET
        var result: UnsafeMutablePointer<addrinfo>?
        guard getaddrinfo(host, "123", &hints, &result) == 0, let addr = result else { return nil }
        defer { freeaddrinfo(addr) }
        let fd = socket(AF_INET, SOCK_DGRAM, 0)
        guard fd >= 0 else { return nil }
        defer { close(fd) }
        guard connect(fd, addr.pointee.ai_addr, addr.pointee.ai_addrlen) == 0 else { return nil }
        let wall = Date().timeIntervalSince1970
        let request = NTP.request(wall)
        var packet = [UInt8](repeating: 0, count: 512)
        var event = pollfd(fd: fd, events: Int16(POLLIN), revents: 0)
        let start = uptime()
        guard send(fd, request, request.count, 0) == request.count,
              poll(&event, 1, 800) == 1 else { return nil }
        let size = recv(fd, &packet, packet.count, MSG_DONTWAIT)
        let end = uptime()
        guard size >= 48 else { return nil }
        return NTP.sample(packet, request: request, sent: start, received: end, wall: wall)
    }

    private static func web(_ source: Source) async -> Sample? {
        let config = URLSessionConfiguration.ephemeral
        config.httpShouldSetCookies = false
        config.httpCookieStorage = nil
        config.urlCache = nil
        config.urlCredentialStorage = nil
        config.timeoutIntervalForResource = 2
        let session = URLSession(configuration: config)
        defer { session.invalidateAndCancel() }
        let url = URL(string: source == .jd ? "https://api.m.jd.com/" :
            "https://h5api.m.taobao.com/h5/mtop.common.gettimestamp/1.0/")!
        var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData)
        request.httpMethod = source == .jd ? "HEAD" : "GET"
        request.setValue("no-cache", forHTTPHeaderField: "Cache-Control")
        let format = DateFormatter()
        format.locale = Locale(identifier: "en_US_POSIX")
        format.timeZone = TimeZone(secondsFromGMT: 0)
        format.dateFormat = "EEE, dd MMM yyyy HH:mm:ss 'GMT'"
        var samples: [Sample] = []
        var previous = 0.0
        for index in 0..<4 {
            if index > 0 { try? await Task.sleep(nanoseconds: 130_000_000) }
            guard !Task.isCancelled else { return nil }
            let sent = uptime()
            guard let (data, response) = try? await session.data(for: request) else { break }
            let received = uptime()
            guard let http = response as? HTTPURLResponse, http.statusCode == 200,
                  http.url?.host == url.host, let date = http.value(forHTTPHeaderField: "Date"),
                  let stamp = WebStamp.parse(source, data: data,
                    requestID: http.value(forHTTPHeaderField: "x-api-request-id"),
                    date: format.date(from: date), age: http.value(forHTTPHeaderField: "Age")),
                  stamp > previous else { break }
            previous = stamp
            if let sample = Sample(sent: sent, received: received, serverIn: stamp,
                                   serverOut: stamp, wall: Date().timeIntervalSince1970) {
                samples.append(sample)
            }
        }
        return Sample.estimate(samples)
    }
}
