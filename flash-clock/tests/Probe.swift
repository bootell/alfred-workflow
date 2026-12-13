import Foundation

@main
struct Probe {
    static func main() async {
        for source in Source.allCases where source != .local {
            if let sample = await Sync.fetch(source) {
                let delta = (sample.origin + uptime() - Date().timeIntervalSince1970) * 1000
                print(source.title, "RTT", Int(sample.delay * 1000), "ms, vs Mac", Int(delta), "ms")
            } else {
                print(source.title, "校时失败")
            }
        }
    }
}
