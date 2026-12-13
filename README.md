# Alfred Workflows

A small collection of Alfred workflows for everyday developer utilities.

## Workflows

### JSON Formatter

Parse JSON or Python literal text, repeatedly unwrap nested JSON strings, write the final value as a formatted `.json` file, and open it in the browser.

- Keyword: `json`
- Package: `json-formater/json-formater.alfredworkflow`
- Source: `json-formater/workflow/`

Examples:

```text
json {"a":1}
```

```text
json
```

Running `json` without an argument reads the current clipboard.

### Time Converter

Alfred 6 原生时间转换面板，支持实时时钟、时区切换、秒和毫秒时间戳自动识别、ISO 8601 和日志日期。结果统一精确到秒。

- [安装包](time-converter/time.alfredworkflow) · [使用说明及配置](time-converter/workflow/README.md)
- 输入 `time` 后按一次 ↩ 打开独立窗口，切换应用后保留输入。带参数时先预览，按 ↩ 带入窗口或按 ⌘↩ 复制结果。
- 首次使用时记住 Mac 时区，之后在「设置」中修改会自动保存。可按 IANA 名称、英文城市名或 UTC 偏移搜索时区。

```text
time
time 1700000000987
time 2023-11-14T22:13:20Z
time 2023-11-15 06:13:20
time 20231115061320
```

### Flash Clock

在 Alfred 输入 `clock`，选择「悬浮时钟」。窗口默认置顶，拖动数字移动，拖动边角等比缩放，点太阳或月亮切换主题。点左上角切换本机、北京、淘宝或京东时间，网络时间源每分钟自动校时。

- [安装包](flash-clock/flash-clock.alfredworkflow) · [校时原理与使用说明](flash-clock/workflow/README.md)
- 显示到毫秒，联网时定期采样并补偿往返延迟，不修改系统时间。京东网关提供的估算值可能与订单系统有差异。
- 需要 macOS 14 或更高版本。安装包内含 Swift 原生应用，运行时无需安装开发工具。

### IP Lookup

Look up IP geolocation for IP addresses, domains, or the current public IP.

- Keyword: `ip`
- Package: `ip-lookup/ip-lookup.alfredworkflow`
- Source: `ip-lookup/workflow/`

Examples:

```text
ip
ip 8.8.8.8
ip 2001:4860:4860::8888
ip example.com
```

The workflow supports these Alfred user configuration values:

- `KEYWORD`: trigger keyword. Default: `ip`
- `LANGUAGE`: ip-api response language. Default: `zh-CN`
- `TIMEOUT_SECONDS`: network timeout in seconds. Default: `5`

IP Lookup returns location (`country regionName city district`), network items (`isp`, then `org`), and optional `IP Flags` (`mobile`, `proxy`, or `mobile / proxy`). For an empty query, the first item shows the current public IP address, followed by those same lookup details. Private or reserved IP ranges show only a single `private` or `reserved` item with the `IP Flags` subtitle.

### Youdao Dictionary

查询有道词典的中文和英文词、短语，或使用有道智云文本翻译官方 v3 API 进行中英双向句子翻译；仅支持中文和英文。

- Keyword: `yd`
- Package: `youdao-dictionary/youdao-dictionary.alfredworkflow`
- Source: `youdao-dictionary/workflow/`

工作流坚持字典释义优先：当前语言的 `ec/ce` 有释义时，完全保留音标、释义和词形展示。没有当前语言释义且 App Key、App Secret 均已配置时，才调用官方翻译；非空的 `translation[]` 会合并为一条“翻译”结果，并优先于 `web_trans`。未配置或只配置一项凭据时会跳过官方 API，沿用原有 `web_trans` 网络释义；官方翻译成功但 `translation[]` 为空或全是空白时也回退到 `web_trans`。再无结果时显示原有“未找到”，只有实际调用后出现官方请求、服务或响应失败时才显示不可操作的诊断行。

普通回车复制当前行的完整可见标题；直接译文的完整文本同时用于主标题、复制 action 和 Large Type。英文且有音标时，首行使用带喇叭角标的图标，主标题显示左侧英式和右侧美式音标，副标题提示按 `Cmd` 播放英式、按 `Option` 播放美式。中文不显示发音行，缺少音标的英文不显示发音行。按 `Shift Quick Look` 可预览原查询的有道结果页；无结果时回车会打开结果页。直接译文不附带发音 modifier 或词形，普通单词的 UI 和 action 保持不变。

工作流提供一个未绑定的 Hotkey：导入后在 Alfred 工作流编辑器选中 Hotkey，设置热键；它会以 **Show Alfred** 打开 Alfred，使用 **macOS Selection** 并把所选文本加上 `{var:KEYWORD} ` 前缀。macOS Selection 也可能返回所选文件，但文件路径会在网络请求前被拒绝，不会发送给有道。

配置项：

- `KEYWORD`: trigger keyword. Default: `yd`
- `TIMEOUT_SECONDS`: network timeout in seconds. Default: `5`; 同时控制查询、翻译与发音请求，仅接受 `0 < TIMEOUT_SECONDS <= 60`，其他值回退为 `5`。
- `YOUDAO_APP_KEY`: 可选；在有道智云创建应用并开通“文本翻译”服务后取得的 App Key，与 App Secret 同时配置后启用官方直接翻译。
- `YOUDAO_APP_SECRET`: 可选；同一应用的 App Secret，与 App Key 同时配置后启用官方直接翻译。

Alfred 按其官方工作流配置模式把 App Key 和 App Secret 作为普通文本框呈现；两个字段均为可选，会自动去除首尾空白，但不提供密码掩码。修改值保存在本机 Alfred 工作流偏好的 `prefs.plist` 中，不会写入仓库或导出的 `.alfredworkflow` 包；这里不声称它们由 Keychain 保存或加密。请勿提交含真实凭据的诊断输出或文件。

有效查询会发送至未公开的词典接口 `https://dict.youdao.com/jsonapi`，该接口没有稳定性保证。启用官方翻译后，未命中词典的查询还会发送至 `https://openapi.youdao.com/api`，可能产生费用。App Secret 仅用于本地签名。播放发音使用 `https://dict.youdao.com/dictvoice`，预览或打开结果页使用 `https://dict.youdao.com/result`。详见 [Youdao 网络与隐私说明](youdao-dictionary/workflow/README.md)。

### Terminal Finder

在访达、macOS 自带的 Terminal 和 iTerm 之间打开当前目录。

- `ft` / `fi` 在 Terminal / iTerm 中打开当前访达目录。
- `tf` / `if` 在访达中打开当前 Terminal / iTerm 会话的目录。

双击 [Terminal Finder 安装包](terminal-finder/terminal-finder.alfredworkflow) 导入 Alfred。在来源应用打开文件夹或终端会话后，输入关键词并回车。首次触发时，按 macOS 提示允许 Alfred 控制来源应用。需要 `/usr/bin/python3` 3.9 或更高版本。

从终端切换到访达时，读取本机前台进程的工作目录。SSH 和 tmux 会话仅能定位到本机终端进程所在目录。

Terminal Finder 参考了上游工作流，彩色图标以上游图标为基础。 [LeEnno/alfred-terminalfinder](https://github.com/LeEnno/alfred-terminalfinder)

## Installation

1. Download the `.alfredworkflow` file for the workflow you want to use.
2. Open the file with Alfred.
3. Review the workflow configuration in Alfred, then import it.

The packaged workflow files are included in this repository:

- `json-formater/json-formater.alfredworkflow`
- `time-converter/time.alfredworkflow`
- `flash-clock/flash-clock.alfredworkflow`
- `ip-lookup/ip-lookup.alfredworkflow`
- `youdao-dictionary/youdao-dictionary.alfredworkflow`
- `terminal-finder/terminal-finder.alfredworkflow`

## Requirements

- macOS
- Alfred with workflow support
- Python-based workflows use the standard library at `/usr/bin/python3`.
- Flash Clock ships a macOS 14+ universal app built with Swift and AppKit.

## Recommended Workflows

以下工作流由第三方维护，点击名称即可前往 Alfred Gallery 安装。

- [Window Manager](https://alfred.app/workflows/acidham/window-manager/)（Acidham）— 输入 `wm` 查看窗口尺寸选项，也可以设置快捷键来移动窗口、调整大小或排列窗口。

## Development

Run the tests from the repository root:

```sh
python3 -m unittest discover -s json-formater/tests
python3 -m unittest discover -s time-converter/tests
python3 -m unittest discover -s flash-clock/tests
python3 -m unittest discover -s ip-lookup/tests
python3 -m unittest discover -s youdao-dictionary/tests
python3 -m unittest discover -s terminal-finder/tests
```

Rebuild Flash Clock with `python3 flash-clock/build.py` on a Mac with Xcode Command Line Tools.

Project layout:

```text
json-formater/
  workflow/          JSON Formatter source files
  tests/             JSON Formatter tests
  json-formater.alfredworkflow

time-converter/
  workflow/          Time Converter source files
  tests/             Time Converter tests
  time.alfredworkflow

flash-clock/
  workflow/          Swift source and Alfred configuration
  tests/             Offline tests and optional network probe
  build.py           Universal app and package builder
  flash-clock.alfredworkflow

ip-lookup/
  workflow/          IP Lookup source files
  tests/             IP Lookup tests
  ip-lookup.alfredworkflow

youdao-dictionary/
  workflow/          Youdao Dictionary source files
  tests/             Youdao Dictionary tests
  youdao-dictionary.alfredworkflow

terminal-finder/
  workflow/          Terminal Finder source files
  tests/             Terminal Finder tests
  terminal-finder.alfredworkflow
```
