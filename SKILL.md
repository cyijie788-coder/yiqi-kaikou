---
name: yiqi-kaikou
description: 奕起聊车个人定制版声音克隆与配音工坊（基于 kaikou 深度定制）：带「奕起聊车」专属视觉控制台、6套多行业参考模板与66条示范读音、3秒麦克风增益校准、提词器重音与气口标注、去掉无意义打星的极简盲听挑声页、一键清脆精修（polish）与多模型盲听对比（compare），以及参考清理、本地/云端克隆衔接、口播改成人话与响度后期整套流程。Use when the user wants voice cloning, 奕起聊车配音, 声音克隆, 克隆配音, AI 配音去 AI 味, 口播稿改成人话, or natural-sounding TTS narration.
---

# 奕起开口 · 声音工坊（个人定制版）

本 skill 基于 [kaikou](https://github.com/syydaniel/kaikou) 深度定制并独立保存于 `~/.gemini/config/skills/yiqi-kaikou`，保留上游 `kaikou` 原样不动。

## 本机运行环境与专属命令

专属启动器 `~/.local/bin/yiqi-kaikou` 复用 `~/.local/share/kaikou` 独立 Python 3.12 环境与 FFmpeg/ffprobe，不触碰系统 Python 3.9：

- `yiqi-kaikou doctor` — 检查本机依赖
- `yiqi-kaikou recorder [--preset default|auto|knowledge|tech|business|ecommerce] --out ref/raw [--port 8771]` — 启动「奕起聊车 · 参考录音台」
- `yiqi-kaikou audition <round_dir> [--port 8772]` — 启动「奕起聊车 · 盲听挑声页」（已去掉打星）
- `yiqi-kaikou compare --ref ref.wav --text script.txt --out round_dir [--models qwen4,qwen,voxcpm,longcat] [--polish] [--serve]` — 多模型一键生成并送入盲听对比
- `yiqi-kaikou polish <input.wav|vo_dir> --out out.wav [--preset crisp|brisk|warm] [--compare round_dir]` — 一键去闷/压齿音/高频提亮/WSOLA提速/收紧长停顿，可选生成精修前后对比轮次
- `yiqi-kaikou make_round ...` — 手动整理盲听轮次
- `yiqi-kaikou gen_demos [--all | --preset <id>] [--force]` — 重新生成或更新 `tools/recorder/demos/` 里的示范读音 MP3
- `yiqi-kaikou ref_prep` / `voice` / `lint_script` / `polyphone` / `pace` / `tempo` / `timeline` / `fx` — 对应流程各阶段工具
- `yiqi-kaikou python /绝对路径/脚本.py` — 用同环境跑自定义脚本

## 专属定制内容

1. **个人视觉系统**：品牌配置集中在 `tools/brand.json`（默认深色碳纤 + 奕起聊车红橙主色，页面右上角支持一键切换深/浅色模式，随时改 `brand.json` 即可换标题、徽章与标语）。
2. **6 套多行业参考模板 + 66 条示范读音**：
   - `tools/recorder/lists/presets.json` 注册了 **通用默认（`default`）、汽车科普（`auto`）、知识付费（`knowledge`）、科技数码（`tech`）、商业财经（`business`）、好物带货（`ecommerce`）** 六套模板，录音页顶部可直接点击切换（各行业录音分目录保存互不覆盖）。
   - 每套均配好 `emotion_tags`、`reading_guide` 与 11 条对应示范音频（`S1`–`S5` + `V_1`–`V_6`，共 66 条 MP3），支持快捷键 **`D`** 试听与 `0.9x / 1.0x / 1.1x` 倍速；开录自动暂停示范音防串音。
3. **3 秒麦克风增益校准 + 提词器重音与气口标注**：
   - 录音台顶部提供「校准音量（3 秒）」按钮，实测人声峰值是否在 `-18 ~ -6 dB` 绿区，直接给出“调低/调高约几 dB”的建议，从源头避免削波黄灯。
   - 提词器支持 `**重音词**` 高亮与 `/`（轻换气）、`//`（稍停半拍）标记，并可右上角一键开关「标注：开 / 关」；底层 `.txt` 逐字稿与 Whisper 核对保持纯净文本不受标记干扰。
4. **盲听页去掉打星**：只保留按 `0` 听原声、按 `1–9` 盲听拉平响度后的候选、可选填一句话备忘，以及「就选这个」一键揭晓；`picks.json` 仍与原流程兼容。
5. **一键精修（`polish`）与多模型对比（`compare`）**：
   - `polish.py` 提供 `crisp`（清脆去闷）、`brisk`（紧凑快节奏）、`warm`（温和播客）三档纯人声处理（不合成任何音效或 BGM），用 `--compare` 直接输出精修前/后盲听对比。
   - `compare.py` 同台跑 `qwen4`、`qwen`（bf16）、`voxcpm`（44.1 kHz）、`longcat` 并支持 `--extra` 混入云端/外部音轨。

## 本机实录与选型经验（重要）

- **麦克风与增益**：使用大疆无线麦（`Wireless Mic Rx`）前，先确认「系统设置 → 声音 → 输入」已切到 `Wireless Mic Rx`；开录前先点「校准音量（3 秒）」，让峰值落在 `-18 ~ -6 dB` 绿区，避免重音摸到 `0 dB` 削波变黄。
- **高保真清脆感（避坑 4bit 发闷/口水音）**：本地 `Qwen3-TTS 4bit`（24 kHz）容易偏闷、带湿杂音且偏拖沓。追求接近 `48 kHz` 原声的清脆利落感时：
  1. 用 `yiqi-kaikou compare` 同时拉出全精度 **`Qwen3-TTS bf16`** 与 **`44.1 kHz VoxCPM1.5`**（或 `--extra` 接入云端克隆）同场盲听；
  2. 配合 `yiqi-kaikou polish --preset crisp`（或 `brisk`）做轻度去闷、压齿音、提速与长停顿收紧。
- **汽车作品默认交付路径**：为「奕起聊车」或汽车内容生成最终配音成品时，按规则保存到 `~/Desktop/奕起聊车作品/录音`（保留旧版不覆盖）。

## 七步，四个停顿（细节见 `docs/`）

| 步 | 做什么 | 产出 | 细节 |
|---|---|---|---|
| 1 录音与预处理 | 空录 5 秒测底噪 + 3 秒校准音量；听示范看标注录音；清理参考 | `ref/room.wav`、`ref/*_clean.wav` | `docs/01_录音与预处理.md` |
| 2 分场景录参考 | 讲解、聊天、讲故事、中英夹杂、有劲的开场，每种 3 遍 | `ref/<场景>/` | `docs/02_分场景参考.md` |
| ⏸ 停一 | 用没念过的试听稿，跑多模型/参考对照，盲听直接挑最像的 | `ref/audition/round1/picks.json` | `tools/audition/README.md` |
| 3 克隆 | 一句一句生成，每句 4 遍 | `vo/takes/` | `docs/03_克隆.md` |
| 4 挑句 | 先看念对，再看像不像，最后看音高协调 | `vo/lines/` | `docs/04_挑句.md` |
| ⏸ 停二 | 试听 30 到 60 秒确认声音 | `vo/sample.wav` | |
| 5 改文案 | 把机器感重或拗口的句子改成人话，只重配改过的句子 | `script.txt` 新版 | `docs/05_改文案.md` |
| ⏸ 停三 | 改过的稿子和重配句子确认 | | |
| 6 后期 | 一键精修（`polish`）或变速、停顿规整、逐句响度拉平 | `vo/narration.wav` | `docs/06_后期.md` |
| 7 音效设计（可选） | 空谷回响、老式录音机、水下说话（注意只用真实音源，不用合成器） | `vo/fx/` | `docs/07_音效设计.md` |
| ⏸ 停四 | 整条旁白和检查报告一起交付 | | |
