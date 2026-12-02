#!/usr/bin/env python3
"""多模型一键对比：同一份参考音频和试听稿，自动跑本地多引擎（Qwen 4bit / Qwen bf16 / VoxCPM1.5 / LongCat），
可选混入外部/云端音轨（--extra）和一键精修版（--polish），直接送进无打星盲听页。"""
import argparse
import glob
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf

HERE = Path(__file__).resolve().parent
VOICE_PY = HERE / "voice.py"
POLISH_PY = HERE / "polish.py"
MAKE_ROUND = HERE / "audition" / "make_round.py"
AUDITION_SERVER = HERE / "audition" / "server.py"


def resolve_local_snapshot(repo_id: str) -> str:
    """如果本地缓存存在且没 refs/main，直接返回 snapshots/<rev> 目录，避免离线报错"""
    hub = Path(os.environ.get("HF_HOME", Path.home() / ".cache/huggingface")) / "hub"
    m_dir = hub / ("models--" + repo_id.replace("/", "--")) / "snapshots"
    if m_dir.is_dir():
        snaps = sorted([p for p in m_dir.iterdir() if p.is_dir()])
        if snaps:
            return str(snaps[-1])
    return repo_id


def parse_script_lines(script_path: Path):
    items = []
    for raw in script_path.read_text("utf-8").splitlines():
        l = raw.strip()
        if not l or l.startswith(("#", "@", "[")):
            continue
        pause = 0.45
        if "|" in l:
            l, p = l.rsplit("|", 1)
            pause = float(p)
            l = l.strip()
        say = re.sub(r"\{([^}]*)=>[^}]*\}", r"\1", l).replace("*", "")
        if say:
            items.append((say, pause))
    return items


def stitch_lines(wavs_and_pauses, sr: int) -> np.ndarray:
    parts = []
    for i, (y, pause) in enumerate(wavs_and_pauses):
        parts.append(y.astype(np.float32))
        if i < len(wavs_and_pauses) - 1:
            parts.append(np.zeros(int(pause * sr), dtype=np.float32))
    return np.concatenate(parts)


def run_qwen(model_key: str, repo_id: str, script_path: Path, ref_wav: Path, work_dir: Path,
             takes: int, like_paths: list[str]) -> Path:
    model_arg = resolve_local_snapshot(repo_id)
    out_dir = work_dir / f"run_{model_key}"
    cmd = [
        sys.executable, str(VOICE_PY),
        str(script_path), str(out_dir),
        "--ref", str(ref_wav),
        "--model", model_arg,
        "--lang", "zh",
        "--takes", str(takes),
    ]
    if like_paths:
        cmd += ["--like", *like_paths]
    env = os.environ.copy()
    if Path(model_arg).is_dir():
        env["HF_HUB_OFFLINE"] = "1"
    subprocess.run(cmd, env=env, check=True)

    # 拼出整条 WAV
    stitched = out_dir / "stitched.wav"
    lines = sorted((out_dir / "lines").glob("L*.wav"))
    if not lines:
        raise RuntimeError(f"{model_key} 未生成 lines/*.wav")
    import json
    parts, sr = [], None
    for i, w in enumerate(lines):
        y, s = sf.read(str(w), dtype="float32", always_2d=True)
        y = y.mean(1)
        sr = sr or s
        parts.append(y)
        if i < len(lines) - 1:
            try:
                p = float(json.loads(w.with_suffix(".json").read_text("utf-8")).get("pause", 0.45))
            except Exception:
                p = 0.45
            parts.append(np.zeros(int(p * sr), dtype=np.float32))
    sf.write(str(stitched), np.concatenate(parts), sr, subtype="PCM_24")
    return stitched


def prepare_voxcpm_ref(ref_wav: Path, dst_wav: Path):
    """按 docs/03_克隆.md：44.1kHz，结尾只留 0.05s + 淡出，防止 VoxCPM 一直生成静音"""
    y, sr = sf.read(str(ref_wav), dtype="float32", always_2d=True)
    y = y.mean(1)
    if sr != 44100:
        y = librosa.resample(y, orig_sr=sr, target_sr=44100)
        sr = 44100
    db = 20 * np.log10(np.abs(y) + 1e-9)
    on = np.nonzero(db > max(db.max() - 42, -52))[0]
    if len(on):
        end = min(len(y), int(on[-1] + 0.05 * sr))
        y = y[:end]
    f = min(int(0.02 * sr), len(y) // 8)
    if f > 0:
        y[-f:] *= np.linspace(1.0, 0.0, f, dtype=np.float32)
    sf.write(str(dst_wav), y, sr, subtype="PCM_24")


def trim_leading_silence(y: np.ndarray, sr: int, lead: float = 0.08) -> np.ndarray:
    db = 20 * np.log10(np.abs(y) + 1e-9)
    on = np.nonzero(db > max(db.max() - 42, -52))[0]
    if not len(on):
        return y
    s = max(0, int(on[0] - lead * sr))
    return y[s:]


def run_voxcpm(script_items, ref_wav: Path, ref_text: str, work_dir: Path) -> Path:
    import mlx.core as mx
    from mlx_audio.tts.utils import load_model

    class CharTokenizer:
        def __init__(self, tok):
            self.tok = tok
            self.multi = {t for t in tok.get_vocab() if len(t) >= 2 and all("一" <= c <= "\u9fff" for c in t)}

        def encode(self, text):
            out = []
            for t in self.tok.tokenize(text):
                c = t.replace("▁", "")
                out.extend(list(c) if c in self.multi else [t])
            return self.tok.convert_tokens_to_ids(out)

    vref = work_dir / "voxcpm_ref_44k.wav"
    prepare_voxcpm_ref(ref_wav, vref)
    y_ref, _ = sf.read(str(vref), dtype="float32")
    ref_mx = mx.array(y_ref)

    model_arg = resolve_local_snapshot("mlx-community/VoxCPM1.5")
    model = load_model(model_arg)
    model.tokenizer = CharTokenizer(model.tokenizer)

    run = lambda res: np.concatenate([np.array(r.audio, dtype=np.float32).reshape(-1) for r in res])
    chunks = []
    for idx, (text, pause) in enumerate(script_items, 1):
        L = len(model.tokenizer.encode(text))
        y = None
        for _ in range(3):
            y = run(model.generate(
                text=text, ref_audio=ref_mx, ref_text=ref_text,
                max_tokens=L * 6 + 10, inference_timesteps=10, cfg_value=2.0,
            ))
            if len(y) / 44100 * 6.25 < L * 6:
                break
        y = trim_leading_silence(y, 44100)
        chunks.append((y, pause))
        print(f"  [VoxCPM1.5] {idx}/{len(script_items)} ({len(y)/44100:.2f}s)", flush=True)

    out_wav = work_dir / "voxcpm.wav"
    sf.write(str(out_wav), stitch_lines(chunks, 44100), 44100, subtype="PCM_24")
    return out_wav


def run_longcat(script_items, ref_wav: Path, ref_text: str, work_dir: Path) -> Path:
    import mlx.core as mx
    from mlx_audio.tts.utils import load_model

    y_ref, sr = sf.read(str(ref_wav), dtype="float32", always_2d=True)
    y_ref = y_ref.mean(1)
    if sr != 24000:
        y_ref = librosa.resample(y_ref, orig_sr=sr, target_sr=24000)
    peak = float(np.abs(y_ref).max() + 1e-9)
    y_ref = y_ref * np.float32((10 ** (-6.0 / 20)) / peak)
    ref_mx = mx.array(y_ref)

    model_arg = resolve_local_snapshot("mlx-community/LongCat-AudioDiT-1B-bf16")
    model = load_model(model_arg)
    run = lambda res: np.concatenate([np.array(r.audio, dtype=np.float32).reshape(-1) for r in res])

    chunks = []
    for idx, (text, pause) in enumerate(script_items, 1):
        y = run(model.generate(
            text=text, ref_audio=ref_mx, ref_text=ref_text,
            guidance_method="apg", cfg_strength=4.0, steps=16, seed=42,
        ))
        chunks.append((y, pause))
        print(f"  [LongCat] {idx}/{len(script_items)} ({len(y)/24000:.2f}s)", flush=True)

    out_wav = work_dir / "longcat.wav"
    sf.write(str(out_wav), stitch_lines(chunks, 24000), 24000, subtype="PCM_24")
    return out_wav


def main():
    ap = argparse.ArgumentParser(description="奕起开口 · 多模型一键盲听对比")
    ap.add_argument("--ref", required=True, help="参考音频 ref.wav（旁边需有同名 .txt）")
    ap.add_argument("--text", required=True, help="试听稿路径（script.txt 格式或纯文本）")
    ap.add_argument("--out", required=True, help="输出盲听轮次目录")
    ap.add_argument("--models", default="qwen4,qwen,voxcpm", help="逗号分隔：qwen4,qwen,voxcpm,longcat")
    ap.add_argument("--real", default="", help="本人对照真录音（建议用 like/ 里的一句）")
    ap.add_argument("--like", nargs="*", default=[], help="传给千问 voice.py 的 --like 对照录音")
    ap.add_argument("--extra", nargs="*", default=[], help="额外对比音轨，如 云端模型=cloud.wav")
    ap.add_argument("--takes", type=int, default=2, help="千问每句生成遍数")
    ap.add_argument("--polish", action="store_true", help="为每个模型额外生成一版 crisp 精修对比")
    ap.add_argument("--serve", action="store_true", help="生成后直接启动盲听页服务")
    ap.add_argument("--port", type=int, default=8772, help="盲听页端口")
    args = ap.parse_args()

    ref_wav = Path(args.ref).expanduser().resolve()
    ref_txt_path = ref_wav.with_suffix(".txt")
    if not ref_wav.is_file() or not ref_txt_path.is_file():
        sys.exit(f"需要同时存在参考音频与同名逐字稿：{ref_wav} / {ref_txt_path}")
    ref_text = ref_txt_path.read_text("utf-8").strip()

    script_path = Path(args.text).expanduser().resolve()
    script_items = parse_script_lines(script_path)
    if not script_items:
        sys.exit(f"文稿为空：{script_path}")

    out_round = Path(args.out).expanduser().resolve()
    work_dir = out_round / "_work"
    work_dir.mkdir(parents=True, exist_ok=True)

    models = [m.strip().lower() for m in args.models.split(",") if m.strip()]
    candidates = []
    errors = []

    for m in models:
        print(f"=== 开始生成模型：{m} ===", flush=True)
        try:
            if m == "qwen4":
                w = run_qwen("qwen4", "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-4bit",
                             script_path, ref_wav, work_dir, args.takes, args.like)
                candidates.append((f"{ref_wav.parent.name}__qwen__4bit", w))
            elif m == "qwen":
                w = run_qwen("qwen", "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-bf16",
                             script_path, ref_wav, work_dir, args.takes, args.like)
                candidates.append((f"{ref_wav.parent.name}__qwen__bf16", w))
            elif m == "voxcpm":
                w = run_voxcpm(script_items, ref_wav, ref_text, work_dir)
                candidates.append((f"{ref_wav.parent.name}__voxcpm__44k", w))
            elif m == "longcat":
                w = run_longcat(script_items, ref_wav, ref_text, work_dir)
                candidates.append((f"{ref_wav.parent.name}__longcat__bf16", w))
            else:
                errors.append((m, f"未知模型 key：{m}"))
        except Exception as exc:
            print(f"  [跳过] 模型 {m} 运行失败：{exc}", file=sys.stderr, flush=True)
            errors.append((m, str(exc)))

    if args.polish and candidates:
        polished = []
        for cid, w in candidates:
            pw = work_dir / f"{cid}_crisp.wav"
            subprocess.run([sys.executable, str(POLISH_PY), str(w), "--out", str(pw), "--preset", "crisp"], check=True)
            polished.append((f"{cid}_crisp", pw))
        candidates.extend(polished)

    for item in args.extra:
        if "=" in item:
            name, path = item.split("=", 1)
            candidates.append((name.strip(), Path(path).expanduser().resolve()))
        else:
            p = Path(item).expanduser().resolve()
            candidates.append((p.stem, p))

    if not candidates:
        sys.exit("没有任何模型或外部音频成功生成，无法构建盲听轮次")

    display_txt = "\n".join(t for t, _ in script_items)
    cmd = [sys.executable, str(MAKE_ROUND), str(out_round), "--text", display_txt, "--force"]
    if args.real:
        cmd += ["--real", str(Path(args.real).expanduser().resolve())]
    for cid, w in candidates:
        cmd.append(f"{cid}={w}")
    subprocess.run(cmd, check=True)

    if errors:
        print("部分模型未完成：", errors, flush=True)
    print(f"COMPARE_READY：{out_round}（共 {len(candidates)} 个对比版本）", flush=True)

    if args.serve:
        subprocess.run([sys.executable, str(AUDITION_SERVER), str(out_round), "--port", str(args.port)], check=True)


if __name__ == "__main__":
    main()
