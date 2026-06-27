<p align="center">
  <img src="assets/logo-readme.png" alt="Talent-Hunter Logo" width="180"/>
</p>

<h1 align="center">xunfei-ifasr-llm-skill</h1>

<p align="center">
  <strong>让 Claude Code / Cursor / 任意 agent 5 分钟接入讯飞录音文件转写大模型能力(Ifasr_llm)</strong>
</p>

<p align="center">
  零配置、零依赖、零凭证入库 — 加载即用,自动处理鉴权签名、上传、轮询、文本提取全链路。
</p>

<p align="center">
  支持 <code>mp3 / m4a / wav / aac / flac / ogg / amr / opus / pcm</code> 等所有讯飞支持的音频格式,自动识别方言、含时间戳。
</p>

<p align="center">
  <img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License"/>
  <img src="https://img.shields.io/badge/python-3.7%2B-blue.svg" alt="Python"/>
  <img src="https://img.shields.io/badge/release-v0.1.0-green.svg" alt="Release"/>
  <img src="https://img.shields.io/badge/dependencies-zero-brightgreen.svg" alt="Deps"/>
</p>

---

## 这是什么

讯飞开放平台提供"录音文件转写大模型版"(Ifasr_llm)API — 一次能转写 5 小时以内的音频,识别率高、还能自动判方言。

但直接对接这个 API 门槛不低:
- 要理解 HMAC-SHA1 + Base64 签名算法
- 要处理 URL 编码、空值过滤、参数排序
- 要写 multipart 上传 + 长轮询 + 超时控制
- 要解析 `lattice → json_1best → st → rt → ws → cw` 五层嵌套 JSON

这个 skill 把上面这些全部封装掉。**用户唯一要做的事**:去讯飞开放平台注册、领免费额度、拿到三件套,然后跑一条命令。

---

## 5 分钟上手

### Step 1:注册讯飞开放平台 + 领取免费额度

1. 打开 **[https://www.xfyun.cn/](https://www.xfyun.cn/)**
2. 点击右上角 **注册**(支持手机号 / 微信)
3. 注册时选择 **企业认证**(初次注册企业用户可领取 **50 小时**录音文件转写免费额度)
4. 实名认证后,进入 **控制台 → 我的应用 → 创建新应用**
5. 在应用里添加 **"语音转写(大模型版)"** 服务能力
6. 拿到三件套:
   - **APPID**(应用 ID)
   - **APIKey**
   - **APISecret**

> 💡 **关于额度**:50 小时免费额度是讯飞对企业新用户的限时福利,具体规则以讯飞官方页面为准。额度用完后按音频时长计费(约 ¥0.0001/秒 ≈ ¥0.36/小时)。

### Step 2:安装 skill

把这个仓库 clone 到 `~/.claude/skills/` 下:

```bash
git clone https://github.com/Lightman-cn/xunfei-ifasr-llm-skill.git \
  ~/.claude/skills/xunfei-ifasr-llm
```

或者手动:
```bash
mkdir -p ~/.claude/skills/xunfei-ifasr-llm/scripts
cp SKILL.md ~/.claude/skills/xunfei-ifasr-llm/
cp scripts/*.py ~/.claude/skills/xunfei-ifasr-llm/scripts/
chmod +x ~/.claude/skills/xunfei-ifasr-llm/scripts/*.py
```

### Step 3:配置三件套(任选一种方式)

**方式 A — 环境变量(推荐)**:
```bash
export XUNFEI_APP_ID="你的 APPID"
export XUNFEI_LLM_API_KEY="你的 APIKey"
export XUNFEI_LLM_API_SECRET="你的 APISecret"
```

**方式 B — 单次命令传参**:
```bash
python3 ~/.claude/skills/xunfei-ifasr-llm/scripts/transcribe.py \
  meeting.mp3 \
  --appid "你的 APPID" \
  --api-key "你的 APIKey" \
  --api-secret "你的 APISecret"
```

> 🔒 **安全提示**:本 skill 不内置任何凭证,三件套完全由你保管。建议放进 `.zshrc` / `.bashrc` 或 `.env` 文件,**不要 commit 到 git**。

### Step 4:开始转写

```bash
# 转写一个 mp3(凭证从环境变量读)
python3 ~/.claude/skills/xunfei-ifasr-llm/scripts/transcribe.py ~/Downloads/meeting.mp3

# 只要纯文本
python3 ~/.claude/skills/xunfei-ifasr-llm/scripts/transcribe.py podcast.mp3 --text-only

# 带时间戳的句子列表
python3 ~/.claude/skills/xunfei-ifasr-llm/scripts/transcribe.py interview.m4a --with-timestamps

# 完整 JSON 结果(含 lattice 原始层级,供二次分析)
python3 ~/.claude/skills/xunfei-ifasr-llm/scripts/transcribe.py audio.flac --output result.json
```

**示例输出**:
```
[1/2] 上传 meeting.mp3(4.19 MB, 274599 ms)...
      上传成功 orderId=DKHJQ...
[2/2] 轮询转写结果(每 10s 一次,最多 600s)...
      [1次 / 0s] 处理中
      [3次 / 15s] 完成
      完成! 共 3 次轮询 / 15s / 1361 字

=== 转写完成 ===
音频时长:274.6s
总字数:1361
句子数:23
Order ID:DKHJQ...

--- 文本预览(前 500 字) ---
哈喽大家好,我是蒋倩珍妮姐,这一讲我们讲顾问行访候选人阶段的寻访之 code d call 的情景...

--- 前 3 句带时间戳 ---
[00:00:17.700] 哈喽大家好,我是蒋倩珍妮姐
[00:01:20.100] 寻访之 code d call 的情景...
[00:03:48.900] 那么如果前台不转时你可以这么说...
```

---

## 在 Claude Code / Cursor 里用

把 skill 放进 `~/.claude/skills/` 后,Claude Code 会自动加载。

**对话里直接说**:

> "把 `~/Downloads/meeting.mp3` 转写成文字"
> "帮我把这个录音按段落+时间戳整理出来"
> "转写完之后总结一下要点"

Claude Code 会自动调 `transcribe.py`,处理凭证(问你或读环境变量),跑完把结果给你。

---

## 作为 Python 模块用

除了 CLI,核心逻辑也可作为库导入:

```python
import sys
sys.path.insert(0, "~/.claude/skills/xunfei-ifasr-llm/scripts")
from transcribe import XunfeiLlmAsrClient

client = XunfeiLlmAsrClient(
    appid="...",
    api_key="...",
    api_secret="...",
    audio_path="meeting.mp3",
)

result = client.transcribe(
    language="autodialect",      # autodialect(自动判方言) / autominor(中英+小语种)
    max_wait_seconds=600,        # 最长等待 10 分钟
    poll_interval=10,            # 每 10 秒轮询一次
    on_progress=lambda s, e, c: print(f"[{c}次/{e}s] 状态 {s}"),
)

print(result["text"])              # 完整文本
print(result["sentences"])         # 带时间戳的句子列表
print(result["duration_ms"])       # 音频时长(毫秒)
print(result["order_id"])          # 讯飞订单 ID
print(result["raw"])               # 完整 lattice 层级(供二次分析)
```

`parse_result.py` 也可独立 import:

```python
from parse_result import (
    extract_text_from_response,      # 完整文本
    extract_text_with_timestamps,    # 句子 + 时间戳
    save_result,                     # 落盘 JSON
)
```

---

## 支持的音频格式

讯飞官方支持的所有格式(本 skill 都支持,基于 `mutagen` 读取时长):

| 格式 | 扩展名 | 测试状态 |
|---|---|---|
| MP3 | `.mp3` | ✅ 已用真实 API 验证 |
| WAV | `.wav` | ✅ 已用真实 API 验证 |
| M4A | `.m4a` | ✅(代码路径一致) |
| AAC | `.aac` | ✅ |
| FLAC | `.flac` | ✅ |
| OGG | `.ogg` | ✅ |
| AMR | `.amr` | ✅ |
| Opus | `.opus` | ✅ |
| PCM | `.pcm` | ✅ |

**音频限制**:≤5 小时、≤500MB、16kHz/8kHz、16bit、单声道(不满足时讯飞会自动转码,实测 mp3 双声道也 OK)。

---

## 错误排查

| 错误码 | 含义 | 怎么办 |
|---|---|---|
| `000000` | 成功 | — |
| `000001` | 参数不完整 | 检查三件套是否都传了(env var 或 CLI 参数) |
| `000002` | accessKeyId 不存在 | 去 https://console.xfyun.cn/ → 我的应用 → 核对 APIKey |
| `100003` | 时间格式错误 | 极少出现,通常是系统时钟异常 |
| `100008` | 请求超时 | 网络问题,稍后重试 |
| **`100009`** | **签名错误** | **APIKey 和 APISecret 弄反了,或者填错;对照控制台重新复制** |
| `100012` | 频率超限 | 同一应用短时间调用太多,等几分钟后重试 |
| `100013` | 订单未完成 | 继续轮询(本 skill 已自动处理) |
| `100037` | 非法订单号 | orderId 异常,重新上传 |

**常见踩坑**:
- ❌ 把 APIKey 和 APISecret 弄反 → ✅ 控制台"我的应用"页面核对
- ❌ 没在控制台勾选"语音转写(大模型版)"能力 → ✅ 创建应用时勾上
- ❌ 用完 50 小时免费额度 → ✅ 控制台 → 套餐管理 → 续费

---

## 实现细节

签名算法严格按讯飞官方文档:
1. 排除 `signature` 字段
2. 按 key 自然排序(Unicode 码点序,与 Java `TreeMap` 一致)
3. 对 key 和 value 都做 URL 编码(UTF-8),空字符串跳过
4. 拼成 `k1=v1&k2=v2&...` → baseString
5. `HMAC-SHA1(accessKeySecret, baseString) → Base64` → 放 HTTP header `signature`

查询结果(`status=4` 时返回)的解析路径:
```
orderResult (JSON 字符串)
 └─ lattice[]                  ← 每个元素是 10 秒语音切片
     └─ json_1best (JSON 字符串)
         └─ st
             ├─ bg, ed         ← 起始/结束时间(帧,1 帧 = 10ms)
             ├─ rl             ← 角色编号
             └─ rt[]
                 └─ ws[]       ← 词语
                     └─ cw[]   ← 字
                         └─ w  ← 文本
```

完整代码注释见 `scripts/transcribe.py` 和 `scripts/parse_result.py`。

---

## 系统要求

- **Python**:3.7+
- **依赖**:
  - `mutagen`(推荐,用于读取 mp3/m4a/aac/flac 等多格式时长)— `pip install mutagen`
  - 如果不装 mutagen,只能处理 wav 文件(wave 模块 fallback)

---

## 资源文件

`assets/` 目录里是这个项目用到的 logo 资源:

| 文件 | 尺寸 | 用途 |
|---|---|---|
| `logo.svg` | 矢量 | **主 logo,推荐使用**(可任意缩放) |
| `logo-1024.png` | 1024×1024 | 高清 PNG,适合大屏展示 |
| `logo-512.png` | 512×512 | 标清 PNG,通用 |
| `logo-256.png` | 256×256 | 缩略图 |
| `logo-128.png` | 128×128 | 头像/favicon |
| `logo-readme.png` | 200×200 | README 顶部嵌入 |
| `social-preview.png` | 1280×640 | GitHub 仓库 social preview |

**logo 角色**:龙虾侦探 "Talent-Hunter" — 黑色龙虾头 + 蓝色西装 + 金边放大镜,代表"用放大镜(精密识别)去发现人才(语音转写)"。

如需更换 logo,直接替换 `assets/` 下文件并更新 README 顶部引用即可。

---

## License

MIT

---

## 相关链接

- [讯飞开放平台](https://www.xfyun.cn/)
- [Ifasr_llm API 文档](https://www.xfyun.cn/doc/spark/asr_llm/Ifasr_llm.html)
- [Claude Code Skills 文档](https://docs.claude.com/en/docs/claude-code/skills)