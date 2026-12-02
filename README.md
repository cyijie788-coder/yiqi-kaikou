# 奕起开口 · 声音工坊（`yiqi-kaikou`）

基于开源项目 [syydaniel/kaikou](https://github.com/syydaniel/kaikou)（MIT License）深度定制的个人配音与声音克隆 Skill。
它不只是调一个克隆模型，而是把“怎么录得干净、怎么用对语气、怎么盲听挑声、怎么把稿子改成人话、怎么精修去闷提速”做成一套零代码门槛的本地工作流。

## 相对原版的核心定制

1. **个人品牌工作台界面**：支持在 [`tools/brand.json`](tools/brand.json) 中自定义标题、徽章与标语；录音台与盲听页均升级为深色碳纤 + 赛道红橙控制台风格，支持深/浅色一键切换。
2. **6 套多行业参考模板 + 66 条情感示范读音**：
   - 预置 **通用默认、汽车科普、知识付费、科技数码、商业财经、好物带货** 6 套模板（位于 [`tools/recorder/lists/`](tools/recorder/lists)），网页顶部一键热切换，各行业录音自动分目录存储互不覆盖。
   - 每段朗读与对照句均配套真实合成的示范读音（[`tools/recorder/demos/`](tools/recorder/demos)）与情绪指导，支持快捷键 `D` 试听与 `0.9x / 1.0x / 1.1x` 倍速，开录自动暂停防串音。
3. **3 秒麦克风增益校准 + 提词器重音/气口标注**：
   - 录音台内置「校准音量（3 秒）」，直接检测人声峰值是否落在 `-18 ~ -6 dB` 绿区，给出具体调低/调高多少 dB 的建议。
   - 提词器支持 `**重音词**` 高亮与 `/`（轻换气）、`//`（稍停半拍）标注并可随时开关，底层 `.txt` 逐字稿与 Whisper 核对保持纯净文本。
4. **极简盲听挑声页（去掉无意义打星）**：取消繁琐的打星评分，按 `0` 听原声、`1–9` 盲听拉平响度后的候选，可选写一句备忘，直接点「就选这个」揭晓结果。
5. **一键人声精修（`tools/polish.py`）**：提供 `crisp`、`brisk`、`warm` 三档纯人声处理（轻度去低频浑浊、轻压齿音、高频提亮、WSOLA 变速不变调、收紧过长停顿并统一响度），支持 `--compare` 直接生成精修前后盲听对比。
6. **多模型一键对比（`tools/compare.py`）**：同一份参考音频同时跑 `qwen4`（Qwen3-TTS 4bit）、`qwen`（Qwen3-TTS bf16）、`voxcpm`（44.1 kHz VoxCPM1.5）、`longcat`（LongCat-AudioDiT），并支持 `--extra` 混入云端/外部音轨与 `--polish` 叠加精修版，一键送入盲听页挑选。

## 快速安装与使用

```bash
# 1. 克隆到你的 Agent Skills 目录（例如 Antigravity 全局技能目录）
git clone https://github.com/cyijie788-coder/yiqi-kaikou.git ~/.gemini/config/skills/yiqi-kaikou

# 2. 检查本地环境（依赖 Python 3.10+、ffmpeg、ffprobe、numpy、soundfile、scipy、librosa、pyloudnorm、mlx-audio、mlx-whisper）
python3 tools/doctor.py

# 3. 启动参考录音台（带 6 套行业模板 + 示范读音 + 3 秒音量校准）
python3 tools/recorder/server.py --out ref/raw --port 8771

# 4. 启动盲听挑声页
python3 tools/audition/server.py ref/audition/round1 --port 8772

# 5. 一键人声精修 / 多模型对比
python3 tools/polish.py input.wav --out polished.wav --preset crisp --compare ref/audition/polish_demo
python3 tools/compare.py --ref ref/讲解/ref.wav --text script.txt --out ref/audition/multi --models qwen4,qwen,voxcpm --serve
```

## 目录说明

- `SKILL.md`：供 AI Agent 自动发现与执行的完整工作流指令
- `docs/`：7 步原理与踩坑实测说明
- `tools/`：录音台、盲听页、参考清理、多模型对比、精修、文稿人话检查与后期处理脚本

## 致谢与许可

- 原项目：[syydaniel/kaikou](https://github.com/syydaniel/kaikou)
- 开源协议：[MIT License](LICENSE)
