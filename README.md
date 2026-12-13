# Alfred Workflows

这 6 个工作流都需要 macOS 和 Alfred Powerpack，可以单独安装。点击功能名称查看用法，点击安装包名称下载。双击下载的 `.alfredworkflow` 文件，在 Alfred 中确认配置后导入。

| 功能 | 在 Alfred 中输入 | 安装包 |
| --- | --- | --- |
| [JSON 格式化](#json-格式化) | `json` 或 `json {"a":1}` | [JSON Formatter](json-formater/json-formater.alfredworkflow?raw=true) |
| [时间转换](#时间转换) | `time` 或 `time 1700000000987` | [Time Converter](time-converter/time.alfredworkflow?raw=true) |
| [悬浮时钟](#悬浮时钟) | `clock` | [Flash Clock](flash-clock/flash-clock.alfredworkflow?raw=true) |
| [IP 归属地查询](#ip-归属地查询) | `ip`、`ip 8.8.8.8` 或 `ip example.com` | [IP Lookup](ip-lookup/ip-lookup.alfredworkflow?raw=true) |
| [有道词典](#有道词典) | `yd workflow` 或 `yd 工作流` | [Youdao Dictionary](youdao-dictionary/youdao-dictionary.alfredworkflow?raw=true) |
| [访达与终端](#访达与终端) | `ft`、`tf`、`fi`、`if` | [Terminal Finder](terminal-finder/terminal-finder.alfredworkflow?raw=true) |

**版本要求**

- 时间转换需要 Alfred 6，悬浮时钟需要 macOS 14 或更高版本。
- 除悬浮时钟外，其余工作流都使用 `/usr/bin/python3`，其中时间转换和 Terminal Finder 需要 Python 3.9 或更高版本。

## JSON 格式化

复制一段 JSON，在 Alfred 里输入 `json` 并回车，默认浏览器就会打开排好版的 `.json` 文件。内容较短时也可以直接输入，例如 `json {"a":1}`。

从日志里复制的 JSON 即使转义了多次，也能逐层解析。还可以输入 `{'ok': True}` 这样的 Python 字典。生成的文件保存在 Alfred 的缓存目录里。

<img src="docs/screenshots/json-formatter.jpg" width="640" alt="在 Alfred 输入 json {&quot;a&quot;:1} 后显示 JSON Format 操作">

## 时间转换

输入 `time` 并回车，打开时间转换窗口。上方显示当前时间和时间戳，下方可以在日期和时间戳之间双向转换。点击时区名称就能切换时区。

输入 `time 1700000000987`，在上海时区会看到 `2023-11-15 06:13:20`。按 `⌘↩` 复制结果，按回车在窗口中继续转换。时间戳可以用秒或毫秒，结果精确到秒。

<img src="docs/screenshots/time-converter.jpg" width="640" alt="时间转换窗口显示上海时区的实时时钟，以及时间戳与日期的双向转换结果">

[支持的日期格式和时区设置](time-converter/workflow/README.md)

## 悬浮时钟

输入 `clock`，选中「悬浮时钟」并回车。时钟显示到毫秒，默认置顶。拖动数字可以移动窗口，拖动边角可以缩放，点击太阳或月亮可以切换深浅色。

点击左上角可切换本机时间、北京时间、淘宝时间或京东时间。选择网络时间后，时钟每分钟自动校时一次，不会修改 Mac 的系统时间。

<img src="docs/screenshots/flash-clock.jpg" width="306" alt="悬浮时钟显示北京时间，双向箭头旁的 19 ms 是网络往返耗时">

[校时原理和精度说明](flash-clock/workflow/README.md)

## IP 归属地查询

输入 `ip` 查看自己的公网 IP，输入 `ip 8.8.8.8` 查询指定地址的归属地、运营商和所属组织。选中任意一行，按回车即可复制。

IPv4 和 IPv6 都能查。也可以输入域名，例如 `ip example.com`，此时只查域名解析出的第一个 IP 地址。

<img src="docs/screenshots/ip-lookup.jpg" width="640" alt="查询 8.8.8.8 的归属地、运营商、所属组织和代理标记">

查询使用 ip-api.com 的免费 HTTP 接口，限非商业用途。[语言和超时设置](ip-lookup/workflow/README.md#configuration)

## 有道词典

输入 `yd workflow` 查中文释义，或输入 `yd 工作流` 查英文表达。选中释义按回车复制。选中音标行后，按 `⌘↩` 听英式发音，按 `⌥↩` 听美式发音。

查词会把输入的内容发送给有道，无需申请密钥。想翻译中英文句子，在工作流配置里填入有道智云的 App Key 和 App Secret 即可。只有查不到词典释义时才会调用翻译接口，可能产生费用。

<img src="docs/screenshots/youdao-dictionary.jpg" width="640" alt="查询 workflow 的英美音标、发音快捷键和中文释义">

<details>
<summary>有道词典的配置和网络请求</summary>

- `KEYWORD` 默认为 `yd`。`TIMEOUT_SECONDS` 控制查词、翻译和发音的超时时间，默认 5 秒，最长 60 秒。
- `YOUDAO_APP_KEY` 和 `YOUDAO_APP_SECRET` 均为可选项。两项都填好后才会启用有道智云文本翻译。密钥在配置框中明文显示，保存在 Alfred 的本地偏好文件 `prefs.plist` 中，分享截图时请遮住密钥。
- 查词使用 `https://dict.youdao.com/jsonapi`，翻译使用 `https://openapi.youdao.com/api`。App Secret 只在本机用于签名。
- 播放发音使用 `https://dict.youdao.com/dictvoice`，预览或打开词典网页使用 `https://dict.youdao.com/result`。

[设置划词热键、查看翻译规则和隐私说明](youdao-dictionary/workflow/README.md)

</details>

## 访达与终端

在访达里打开项目文件夹，输入 `ft`，选中「访达 → Terminal」并回车，就能直接在这个目录运行命令。要在访达里打开终端的当前目录，在 Alfred 里输入 `tf` 并回车。

| 终端 | 从访达打开终端 | 从终端打开访达 |
| --- | --- | --- |
| macOS 自带的终端（Terminal） | `ft` | `tf` |
| iTerm | `fi` | `if` |

<img src="docs/screenshots/terminal-finder.jpg" width="640" alt="输入 tf，在访达中打开当前 Terminal 标签页的目录">

首次使用时，按 macOS 提示允许 Alfred 控制相应的应用。使用 SSH 或 tmux 时，访达只能打开本机终端进程所在的目录。

工作流参考了 [LeEnno/alfred-terminalfinder](https://github.com/LeEnno/alfred-terminalfinder)，彩色图标由原项目的图标改绘。

## 其他推荐

[Window Manager](https://alfred.app/workflows/acidham/window-manager/) 由 Acidham 维护，可从 Alfred Gallery 安装。输入 `wm` 选择窗口大小，也可以设置快捷键来移动或排列窗口。

## 开发

每个工作流目录下，`workflow/` 存放源码和 Alfred 配置，`tests/` 存放测试。要运行全部测试，在仓库根目录执行以下命令。

```sh
for tests in */tests
do
  python3 -m unittest discover -s "$tests" || break
done
```

测试或重新打包悬浮时钟需要在 Mac 上安装 Xcode 命令行工具。运行 `python3 flash-clock/build.py` 可生成同时支持 Apple 芯片和 Intel Mac 的安装包。
