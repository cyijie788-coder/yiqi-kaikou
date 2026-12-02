#!/usr/bin/env python3
"""口播音频一键精修：轻度去闷/压齿音/高频提亮 + WSOLA 变速不变调 + 收紧句内长停顿 + 响度对齐。
可选 --compare <round_dir> 自动生成「精修前 vs 精修后」盲听对比轮次。"""
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import pyloudnorm as pyln
import soundfile as sf

HERE = Path(__file__).resolve().parent
MAKE_ROUND = HERE / "audition" / "make_round.py"

PRESETS = {
    "crisp": {
        "desc": "清脆去闷（日常讲解推荐：去低频浑浊 + 轻压齿音 + 空气感提亮 + 1.06x）",
        "tempo": 1.06,
        "max_pause": 0.45,
        "keep_pause": 0.28,
        "lufs": -16.0,
        "eq": "highpass=f=75,equalizer=f=300:t=q:w=1.2:g=-2.0,equalizer=f=6200:t=q:w=2.0:g=-2.5,highshelf=f=9200:g=2.2",
        "comp": "acompressor=threshold=-20dB:ratio=2.2:attack=10:release=120:makeup=1.5",
    },
    "brisk": {
        "desc": "紧凑快节奏（短视频钩子推荐：干脆去拖沓 + 1.10x + -14 LUFS）",
        "tempo": 1.10,
        "max_pause": 0.38,
        "keep_pause": 0.23,
        "lufs": -14.0,
        "eq": "highpass=f=80,equalizer=f=300:t=q:w=1.2:g=-2.2,equalizer=f=6200:t=q:w=2.0:g=-2.5,highshelf=f=9200:g=2.4",
        "comp": "acompressor=threshold=-19dB:ratio=2.4:attack=8:release=110:makeup=1.6",
    },
    "warm": {
        "desc": "温和播客（故事/深聊推荐：保留低频质感 + 柔顺压齿音 + 1.03x）",
        "tempo": 1.03,
        "max_pause": 0.55,
        "keep_pause": 0.34,
        "lufs": -16.0,
        "eq": "highpass=f=68,equalizer=f=140:t=q:w=1.0:g=1.5,equalizer=f=280:t=q:w=1.2:g=-1.0,equalizer=f=6200:t=q:w=2.0:g=-2.0,highshelf=f=9000:g=1.2",
        "comp": "acompressor=threshold=-21dB:ratio=1.9:attack=12:release=140:makeup=1.2",
    },
}


def load_input(path: Path):
    if path.is_dir():
        lines = sorted((path / "lines").glob("L*.wav"))
        if not lines:
            sys.exit(f"文件夹 {path} 里没有 lines/L*.wav")
        parts, sr = [], None
        for i, w in enumerate(lines):
            y, s = sf.read(str(w), dtype="float32", always_2d=True)
            y = y.mean(1)
            if sr is None:
                sr = s
            elif s != sr:
                sys.exit(f"{w.name} 采样率与其他句不一致")
            parts.append(y)
            if i < len(lines) - 1:
                try:
                    pause = float(json.loads(w.with_suffix(".json").read_text("utf-8")).get("pause", 0.4))
                except Exception:
                    pause = 0.4
                parts.append(np.zeros(int(pause * sr), np.float32))
        return np.concatenate(parts), sr
    if not path.is_file():
        sys.exit(f"找不到输入音频：{path}")
    try:
        y, sr = sf.read(str(path), dtype="float32", always_2d=True)
        return y.mean(1), sr
    except Exception:
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d) / "in.wav"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(path), "-ac", "1", "-c:a", "pcm_f32le", str(tmp)], check=True)
            y, sr = sf.read(str(tmp), dtype="float32")
            return y, sr


def tighten_pauses(y: np.ndarray, sr: int, max_pause: float, keep_pause: float):
    """只缩短过长的内部停顿静音，并在接缝处做 15ms 余弦淡入淡出避免咔哒声"""
    hop = max(1, int(0.01 * sr))
    n = len(y) // hop
    if n < 20:
        return y, 0
    rms_db = 20 * np.log10(np.sqrt(np.mean(y[: n * hop].reshape(n, hop) ** 2, axis=1)) + 1e-9)
    speech_p90 = float(np.percentile(rms_db, 90))
    thresh = max(speech_p90 - 36.0, -50.0)
    silent = rms_db < thresh

    # 找出连续静音区间（仅处理中间段，不动开头和结尾安全边界）
    spans = []
    i = 0
    while i < len(silent):
        if silent[i]:
            j = i
            while j < len(silent) and silent[j]:
                j += 1
            dur = (j - i) * 0.01
            if i > 0 and j < len(silent) and dur >= max_pause:
                spans.append((i * hop, min(len(y), j * hop)))
            i = j
        else:
            i += 1
    if not spans:
        return y, 0

    fade = min(int(0.015 * sr), int(keep_pause * sr * 0.3))
    keep_samples = int(keep_pause * sr)
    half_keep = keep_samples // 2

    out = []
    cur = 0
    for s, e in spans:
        if s > cur:
            out.append(y[cur:s])
        head = y[s: s + half_keep].copy()
        tail = y[e - (keep_samples - half_keep): e].copy()
        if fade > 4 and len(head) >= fade and len(tail) >= fade:
            ramp = 0.5 * (1 - np.cos(np.linspace(0, np.pi, fade, dtype=np.float32)))
            head[-fade:] *= (1.0 - ramp)
            tail[:fade] *= ramp
        out.append(head)
        out.append(tail)
        cur = e
    if cur < len(y):
        out.append(y[cur:])
    return np.concatenate(out), len(spans)


def soft_limit(y: np.ndarray, ceil_db: float = -1.5):
    knee_db = ceil_db - 1.0
    k, c = 10 ** (knee_db / 20), 10 ** (ceil_db / 20)
    a = np.abs(y)
    over = a > k
    if not over.any():
        return y
    y = y.copy()
    y[over] = np.sign(y[over]) * (k + (c - k) * np.tanh((a[over] - k) / (c - k)))
    return y


def normalize_lufs(y: np.ndarray, sr: int, target_lufs: float):
    meter = pyln.Meter(sr)
    cur = meter.integrated_loudness(y.astype(np.float64))
    if np.isfinite(cur):
        gain = 10 ** ((target_lufs - cur) / 20)
        y = y * np.float32(gain)
    return soft_limit(y, ceil_db=-1.5)


def polish_audio(y: np.ndarray, sr: int, preset: str, tempo: float, lufs: float, tighten: bool):
    cfg = PRESETS[preset]
    n_tight = 0
    if tighten:
        y, n_tight = tighten_pauses(y, sr, cfg["max_pause"], cfg["keep_pause"])

    af = f"{cfg['eq']},{cfg['comp']},atempo={tempo:.4f},alimiter=limit=-1.5dB:attack=5:release=50"
    with tempfile.TemporaryDirectory() as d:
        src_p = Path(d) / "src.wav"
        dst_p = Path(d) / "dst.wav"
        sf.write(str(src_p), y, sr, subtype="FLOAT")
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-i", str(src_p), "-af", af, "-c:a", "pcm_f32le", str(dst_p)],
            check=True,
        )
        y_out, sr_out = sf.read(str(dst_p), dtype="float32")
    y_out = normalize_lufs(y_out, sr_out, lufs)
    return y_out, sr_out, n_tight


def main():
    ap = argparse.ArgumentParser(description="奕起开口 · 一键语音精修")
    ap.add_argument("input", help="输入音频文件或 voice.py 输出目录")
    ap.add_argument("--out", required=True, help="输出精修 WAV 路径")
    ap.add_argument("--preset", default="crisp", choices=list(PRESETS), help="精修风格预设")
    ap.add_argument("--tempo", type=float, default=0, help="覆盖语速倍率（默认按预设）")
    ap.add_argument("--lufs", type=float, default=0, help="覆盖目标响度 LUFS（默认按预设）")
    ap.add_argument("--no-tighten", action="store_true", help="不收紧句内长停顿")
    ap.add_argument("--compare", default="", help="可选：生成「精修前 vs 精修后」盲听对比目录")
    ap.add_argument("--real", default="", help="配合 --compare：真人对照录音")
    ap.add_argument("--text", default="", help="配合 --compare：试听文稿文件或文本")
    args = ap.parse_args()

    cfg = PRESETS[args.preset]
    tempo = args.tempo if args.tempo > 0 else cfg["tempo"]
    lufs = args.lufs if args.lufs != 0 else cfg["lufs"]

    in_path = Path(args.input).expanduser().resolve()
    out_path = Path(args.out).expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    y_in, sr_in = load_input(in_path)
    y_out, sr_out, n_tight = polish_audio(y_in, sr_in, args.preset, tempo, lufs, not args.no_tighten)
    sf.write(str(out_path), y_out, sr_out, subtype="PCM_24")

    meter = pyln.Meter(sr_out)
    out_lufs = meter.integrated_loudness(y_out.astype(np.float64))
    out_peak = float(20 * np.log10(np.abs(y_out).max() + 1e-9))
    print(f"精修完成 [{args.preset}]：{out_path}")
    print(f"  时长：{len(y_in)/sr_in:.2f}s -> {len(y_out)/sr_out:.2f}s（收紧 {n_tight} 处停顿，语速 {tempo:.2f}x）")
    print(f"  响度：{out_lufs:.1f} LUFS，峰值：{out_peak:.2f} dBFS")

    if args.compare:
        comp_dir = Path(args.compare).expanduser().resolve()
        with tempfile.TemporaryDirectory() as d:
            raw_wav = Path(d) / "raw.wav"
            sf.write(str(raw_wav), y_in, sr_in, subtype="PCM_24")
            cmd = [
                sys.executable, str(MAKE_ROUND), str(comp_dir), "--force",
                f"原版__raw={raw_wav}",
                f"精修_{args.preset}__{args.preset}={out_path}",
            ]
            if args.text:
                cmd += ["--text", args.text]
            if args.real:
                cmd += ["--real", args.real]
            subprocess.run(cmd, check=True)
        print(f"对比盲听轮次已生成：{comp_dir}")
        print(f"  打开试听：yiqi-kaikou audition '{comp_dir}'")


if __name__ == "__main__":
    main()
