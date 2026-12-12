# Youdao Dictionary

用 Alfred 的 `yd` 关键词查询有道词典和翻译句子；仅支持中文和英文，中英双向。输入词、短语或句子后，工作流先查询词典，并坚持字典释义优先：当前语言的 `ec/ce` 有释义时，完全保留原有的音标、释义和词形展示；没有当前语言释义且 App Key、App Secret 均已配置时，才向有道智云文本翻译官方 v3 API 请求直接译文。

官方响应中非空的 `translation[]` 会合并为一条“翻译”结果，并优先于 `web_trans`。未配置或只配置一项凭据时会跳过官方 API，沿用原有 `web_trans` 网络释义；官方翻译成功但 `translation[]` 为空或全是空白时也回退到 `web_trans`。再无结果时显示原有“未找到”，只有实际调用后出现官方请求、服务或响应失败时才显示不可操作的诊断行。

## 使用

- 普通回车：复制当前条目的完整可见标题。直接译文只有一条，完整译文同时用于复制、Large Type 和主标题。
- 英文且有音标时，首行使用带喇叭角标的图标，主标题显示左侧英式和右侧美式音标，副标题提示 `Cmd` 播放英式、`Option` 播放美式。
- 中文不显示发音行，缺少音标的英文不显示发音行。
- `Shift Quick Look`：查看原查询在有道结果页的 Quick Look。
- 没有结果时按回车，会在浏览器中打开有道结果页。直接译文不附带发音 modifier 或词形；普通单词的 UI 和 action 保持不变。

### Hotkey

工作流随附一个未绑定按键的 Hotkey：它的动作是 **Show Alfred**，Argument 选择 **macOS Selection**，并在所选文本前加入精确前缀 `{var:KEYWORD} `。导入后在 Alfred 工作流编辑器中选择该 Hotkey，点击热键录制区域设置你自己的组合键；然后选中文本并按该组合键即可进入查询。macOS Selection 也可能返回所选文件，但文件路径会在网络请求前被拒绝，不会发送给有道。

## 配置与依赖

- `KEYWORD`：触发关键词，默认 `yd`。
- `TIMEOUT_SECONDS`：网络超时秒数，默认 `5`；同时控制查询、翻译与发音请求。仅接受 `0 < TIMEOUT_SECONDS <= 60`，其他值回退为 `5`。
- `YOUDAO_APP_KEY`：可选；在有道智云创建应用并开通“文本翻译”服务后取得的 App Key，与 App Secret 同时配置后启用官方直接翻译。
- `YOUDAO_APP_SECRET`：可选；同一应用的 App Secret，与 App Key 同时配置后启用官方直接翻译。
- 运行时是 `/usr/bin/python3`，仅使用 Python 标准库，没有第三方依赖或捆绑二进制文件。

Alfred 按其官方工作流配置模式把 App Key 和 App Secret 作为普通文本框呈现；两个字段均为可选，会自动去除首尾空白，但不提供密码掩码。修改值保存在本机 Alfred 工作流偏好的 `prefs.plist` 中，不会写入仓库或导出的 `.alfredworkflow` 包；这里不声称它们由 Keychain 保存或加密。请勿提交含真实凭据的诊断输出或文件。

## 请求优先级与失败行为

1. 有效查询先请求 `https://dict.youdao.com/jsonapi`；当前语言的 `ec/ce` 有释义时直接返回词典结果，不调用官方翻译。
2. 没有当前语言释义且 `YOUDAO_APP_KEY`、`YOUDAO_APP_SECRET` 均已配置时，使用 `POST` 请求 `https://openapi.youdao.com/api`。非空 `translation[]` 返回一条可复制译文。
3. 未配置或只配置一项凭据时跳过官方 API；官方调用成功但没有非空译文时也回退，两种情况都使用 `web_trans` 网络翻译。
4. 再无结果时显示“未找到”；只有实际调用官方 API 后发生请求、服务或响应失败时才显示不可操作诊断。

官方 v3 表单字段为 `q`、`from`、`to`、`appKey`、`salt`、`sign`、`signType=v3` 和 `curtime`。签名使用 `SHA-256(appKey + input + salt + curtime + appSecret)`；短文本的 `input` 是原查询，长文本按官方 v3 规则截断后计入长度。App Secret 本身不会发送给 API，也不会放入 URL、日志或 Alfred result；请求只发送 App Key 和由 Secret 计算出的签名。官方接口受账户额度、计费和服务条款约束。

## 网络、隐私与安全

词典请求固定参数为 `q`、`doctype=json`、`jsonversion=2`、`client=mobile` 和 `dicts={"count":3,"dicts":[["ec"],["ce"],["web_trans"]]}`。`jsonapi` 是未公开接口，没有稳定性或 SLA 保证；它只用于词典查询及 `web_trans` 的末级兜底，不承担官方机器翻译。网络适配器可替换，但 Alfred 的显示/动作协议不变。

有效查询会先把查询文本发送到未公开 `jsonapi`；只有当前语言没有词典释义且两项官方凭据均已配置时，才把查询文本、App Key 和签名发送到官方 `openapi`。固定 HTTPS `dict.youdao.com` 和 `openapi.youdao.com` 是唯二的请求主机，不接受任意 URL。查询、翻译与发音网络客户端都拒绝 HTTP 重定向，避免请求被带往其他主机或降级为 HTTP。

发音使用 `https://dict.youdao.com/dictvoice`，固定携带 `audio=<查询文本>`：英文美式 `type=2`、英式 `type=1`；中文不显示发音行，也不生成中文发音动作。结果页使用 `https://dict.youdao.com/result`，携带 URL 编码的 `word=<原查询>` 与 `lang`；Quick Look 与无结果 action 固定使用 `lang=en`，以覆盖英文词典和中英结果页。

本工作流不持久化查询历史、释义、译文或音频；音频只下载到临时文件播放，播放后立即删除。网络、响应或发音失败时，查询显示失败条目，发音显示 macOS 通知；不会自动粘贴、自动朗读、记录历史或写入生词本。含平假名、片假名、韩文、希腊文等非拉丁且非汉字字母时，不支持的语种会在请求前返回不可操作的错误行，不发送网络请求；纯汉字文本按中文处理。

## 实现参考

签名与请求遵循[有道智云文本翻译 API 文档](https://ai.youdao.com/DOCSIRMA/html/trans/api/wbfy/index.html)。词典与直接译文的分层参考了 [CowAgent](https://github.com/zhayujie/CowAgent/blob/master/translate/youdao/youdao_translate.py)、[zotero-pdf-translate](https://github.com/windingwind/zotero-pdf-translate/blob/main/src/modules/services/youdaozhiyun.ts) 和 [YoudaoTranslator](https://github.com/wensonsmith/YoudaoTranslator/blob/master/src/adapters/youdao.ts) 的结构；本工作流按当前官方 v3 协议独立实现，没有复制旧版签名协议，也没有引入第三方依赖。
