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

Convert Unix timestamps and time strings across configurable time zones.

- Keyword: `time`
- Package: `time-converter/time.alfredworkflow`
- Source: `time-converter/workflow/`

Examples:

```text
time
time 1700000000
time 1700000000000
time 2023-11-15 06:13:20
```

The workflow supports these Alfred user configuration values:

- `KEYWORD`: trigger keyword. Default: `time`
- `INPUT_TZ`: time zone used to parse time strings. Default: `Asia/Shanghai`
- `OUTPUT_TZS`: comma-separated output time zones. Default: `Asia/Shanghai`
- `TIME_FORMAT`: display format. Default: `YYYY-MM-DD HH:mm:ss`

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

查询有道词典的中文和英文词、短语或英文句子。

- Keyword: `yd`
- Package: `youdao-dictionary/youdao-dictionary.alfredworkflow`
- Source: `youdao-dictionary/workflow/`

结果依次显示音标（若有）、释义和词形；同一词性的多个义项会按中文分号拆成多行，避免长释义在 Alfred 中显示为省略号。只有当 `ec/ce` 都没有词典释义时，才显示标记为“网络翻译”的 `web_trans` 兜底，覆盖短语和英文句子的查询。普通回车复制当前行的完整可见标题。英文且有音标时，首行使用带喇叭角标的图标，主标题显示左侧英式和右侧美式音标，副标题提示按 `Cmd` 播放英式、按 `Option` 播放美式。中文不显示发音行，缺少音标的英文不显示发音行。按 `Shift Quick Look` 可预览有道结果页；无结果时回车会打开结果页。

工作流提供一个未绑定的 Hotkey：导入后在 Alfred 工作流编辑器选中 Hotkey，设置热键；它会以 **Show Alfred** 打开 Alfred，使用 **macOS Selection** 并把所选文本加上 `{var:KEYWORD} ` 前缀。macOS Selection 也可能返回所选文件，但文件路径会在网络请求前被拒绝，不会发送给有道。

配置项只有：

- `KEYWORD`: trigger keyword. Default: `yd`
- `TIMEOUT_SECONDS`: network timeout in seconds. Default: `5`; 同时控制查询与发音请求，仅接受 `0 < TIMEOUT_SECONDS <= 60`，其他值回退为 `5`。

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
- `ip-lookup/ip-lookup.alfredworkflow`
- `youdao-dictionary/youdao-dictionary.alfredworkflow`
- `terminal-finder/terminal-finder.alfredworkflow`

## Requirements

- macOS
- Alfred with workflow support
- Python 3 available at `/usr/bin/python3`

The workflows use only Python standard library modules.

## Development

Run the tests from the repository root:

```sh
python3 -m unittest discover -s json-formater/tests
python3 -m unittest discover -s time-converter/tests
python3 -m unittest discover -s ip-lookup/tests
python3 -m unittest discover -s youdao-dictionary/tests
python3 -m unittest discover -s terminal-finder/tests
```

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
