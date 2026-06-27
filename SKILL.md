---
name: xunfei-ifasr-llm
description: "调用科大讯飞录音文件转写大模型版 API(Ifasr_llm),把 mp3/m4a/wav/aac/flac/ogg 等音频文件转写为带时间戳的文字。支持中英等多语种、自动判别方言。适用场景:把会议录音、播客、采访录音、视频音轨转成文字稿;猎头把候选人面试录音转文字存档;销售把客户电话录音转文字做跟进。用户在讯飞开放平台开通『语音转写(大模型版)』应用拿到 APPID/APIKey/APISecret 三件套即可使用,本 skill 自动处理签名、上传、轮询、解析全链路。"
metadata: {"clawdbot":{"emoji":"🎙️","requires":{"bins":["python3"]},"primaryEnv":""}}
---

# 讯飞录音文件转写大模型版(Ifasr_llm)

## 这个 skill 解决什么问题

**用户场景**:用户有一个音频文件(会议录音/播客/采访/电话录音),想转成文字。

**手工做很麻烦**——要去讯飞开放平台注册应用、看鉴权文档、写 HMAC-SHA1 签名、处理 multipart 上传、写轮询逻辑、写 lattice 嵌套 JSON 解析。

**这个 skill 一键搞定**。用户在讯飞开放平台开应用、填三件套,直接拿到转写文本。

## 关键原则(必读)

1. **三件套是用户自己的,本 skill 不内置任何凭证** — 用户在讯飞控制台开应用后从环境变量传入
2. **支持几乎所有主流音频格式**(mp3/m4a/wav/aac/flac/ogg/amr/opus 等,≤5h,≤500MB) — 详见官方文档
3. **不写自己重新设计签名/解析** — 严格按讯飞官方文档 + 参考实现来做,避免出怪问题
4. **轮询直到完成或超时**(默认 10 分钟,最长可调到 100 分钟)

## 鉴权参数(用户需要从讯飞控制台拿)

| 参数 | 含义 | 来源 |
|---|---|---|
| `APPID` | 应用 ID | 讯飞控制台 → 我的应用 → APPID |
| `APIKey` | 接入密钥(对应 `accessKeyId`) | 讯飞控制台 → 我的应用 → APIKey |
| `APISecret` | 接入密钥(对应 `accessKeySecret`) | 讯飞控制台 → 我的应用 → APISecret |

**凭证管理 — 三种方式任选**:

1. **环境变量(推荐)**:
   ```bash
   export XUNFEI_APP_ID="52dcb2c5"
   export XUNFEI_LLM_API_KEY="6a776fc98474a9008ed3e355d4130e6b"
   export XUNFEI_LLM_API_SECRET="YzIzNDczNWI5ODBhZWFiNmM3YjEwZmI4"
   ```

2. **命令行参数**:调用脚本时 `--appid/--api-key/--api-secret` 显式传入

3. **用户对话传入**:agent 跑脚本时主动问用户"请提供讯飞三件套"

**绝不**把用户凭证硬编码到 skill 源码里。

## 完整流程(3 步)

### Step 1:上传 + 轮询 + 解析(一条命令搞定)

```bash
python3 {baseDir}/scripts/transcribe.py <audio_file> [options]
```

**选项**:
- `--language autodialect` — 默认(自动判别方言),可选 `autominor`(中英+小语种)
- `--max-wait 600` — 最大等待秒数,默认 600(10 分钟)
- `--poll-interval 10` — 轮询间隔秒数,默认 10
- `--output result.json` — 完整结果落盘(含 lattice 层级,可做后续分析)
- `--text-only` — 只输出纯文本,不要 JSON

**示例**:
```bash
# 最简用法(凭证从环境变量读)
python3 {baseDir}/scripts/transcribe.py /path/to/meeting.mp3

# 指定输出文件
python3 {baseDir}/scripts/transcribe.py meeting.m4a --output meeting.json

# 只要文字
python3 {baseDir}/scripts/transcribe.py podcast.mp3 --text-only
```

### Step 2:查看返回

**默认输出**(`--text-only` 时):
```
[转写完成,共 2345 字]
某某某在会议上说:我们需要在第三季度之前完成...
[00:01:23] 某某某:这一版设计稿比上一版好了很多
[00:01:45] 张三:确实,但还有一些细节要调整
...
```

**完整 JSON 输出**(`--output result.json`):
```json
{
  "text": "完整文本...",
  "duration_ms": 98028,
  "order_id": "DKHJQ...",
  "lattice": [
    {
      "json_1best": {
        "st": {
          "rt": [
            {
              "ws": [
                {"cw": [{"w": "为", "wp": "n", "wc": "0.7511", "wb": 22, "we": 75}]}
              ]
            }
          ]
        }
      }
    }
  ]
}
```

### Step 3:错误处理

- **`000000`** — 成功
- **`000001`** — 参数不完整(检查三件套是否都传了)
- **`100003`** — 时间格式错误(基本不会发生,脚本内部固定)
- **`100008`** — 请求超时(网络问题,重试)
- **`100009`** — 签名错误(APIKey/APISecret 配错了,去控制台核对)
- **`100012`** — 频率超限(等几分钟再试)
- **`100013`** — 订单未完成(继续轮询)
- **`100037`** — 非法订单号(orderId 异常,重新上传)

## 签名算法(参考用,不要手写)

讯飞官方算法:
1. 排除 `signature` 字段
2. 按 key 自然排序
3. 对 key 和 value 都做 URL 编码(UTF-8)
4. 拼成 `key1=v1&key2=v2&...`
5. `HMAC-SHA1(accessKeySecret, baseString) → Base64` → 放 HTTP header `signature`

**容易踩的坑**:
- ❌ 忘了 URL 编码 value
- ❌ 把空字符串 `""` 也参与签名
- ❌ 排序用了 ASCII 而非自然序(本场景两者结果一致)
- ❌ 把 `signature` 字段也参与签名

## 音频时长获取(本 skill 用 mutagen)

参考项目用 `wave` 模块(只支持 wav)。本 skill 用 `mutagen`,支持 mp3/m4a/aac/flac/ogg/amr/opus 等几乎所有格式。

若 mutagen 未装:`pip install mutagen`

## 实现细节

- 完整签名实现见 `{baseDir}/scripts/transcribe.py`
- lattice 文本提取见 `{baseDir}/scripts/parse_result.py`(供高级用法)
- 可被 agent 直接 import 作为 Python 模块:`from transcribe import XunfeiLlmAsrClient`
