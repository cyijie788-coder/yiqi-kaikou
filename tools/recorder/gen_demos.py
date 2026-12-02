#!/usr/bin/env python3
"""为录音清单里的每段朗读文本生成情感示范读音（MP3），支持按行业预设或批量并行生成。"""
import argparse
import concurrent.futures
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PRESETS_FILE = HERE / "lists" / "presets.json"
UVX_BIN = Path.home() / ".local/share/kaikou/bootstrap/bin/uvx"

# 按文件名匹配统一的语气与语速设置（覆盖 S1-S5 与 V_1-V_6）
DEMO_PRESETS = {
    "S1.mp3": ("zh-CN-YunyangNeural", "+2%", "+0Hz"),
    "S2.mp3": ("zh-CN-YunxiNeural", "+5%", "+2Hz"),
    "S3.mp3": ("zh-CN-YunxiNeural", "-5%", "-2Hz"),
    "S4.mp3": ("zh-CN-YunjianNeural", "+4%", "+0Hz"),
    "S5.mp3": ("zh-CN-YunjianNeural", "+10%", "+4Hz"),
    "V_1.mp3": ("zh-CN-YunxiNeural", "-2%", "-2Hz"),
    "V_2.mp3": ("zh-CN-YunxiNeural", "+6%", "+4Hz"),
    "V_3.mp3": ("zh-CN-YunxiNeural", "+8%", "+6Hz"),
    "V_4.mp3": ("zh-CN-YunyangNeural", "+2%", "+0Hz"),
    "V_5.mp3": ("zh-CN-YunyangNeural", "-2%", "+0Hz"),
    "V_6.mp3": ("zh-CN-YunxiNeural", "-4%", "+1Hz"),
}


def find_edge_tts_cmd():
    if shutil.which("edge-tts"):
        return [shutil.which("edge-tts")]
    if UVX_BIN.exists():
        return [str(UVX_BIN), "edge-tts"]
    if shutil.which("uvx"):
        return [shutil.which("uvx"), "edge-tts"]
    sys.exit("找不到 edge-tts 或 uvx，无法生成示范读音")


def collect_jobs(cfg):
    jobs = []
    for it in cfg.get("items", []):
        if it.get("type") not in ("read", "env"):
            continue
        if it.get("lines"):
            line_demos = it.get("line_demos") or []
            for idx, txt in enumerate(it["lines"]):
                fname = line_demos[idx] if idx < len(line_demos) else f"{it['key']}_{idx + 1}.mp3"
                jobs.append((fname, txt))
        elif it.get("text") and it.get("demo"):
            jobs.append((it["demo"], it["text"]))
    return jobs


def synth_one(base_cmd, out_dir, rel_path, text, force):
    dst = (out_dir / rel_path).resolve()
    if dst.exists() and dst.stat().st_size > 1000 and not force:
        return f"跳过：{rel_path}"
    dst.parent.mkdir(parents=True, exist_ok=True)
    bname = Path(rel_path).name
    voice, rate, pitch = DEMO_PRESETS.get(bname, ("zh-CN-YunxiNeural", "+0%", "+0Hz"))
    tmp = dst.parent / f".tmp_{bname}"
    cmd = base_cmd + [
        "--voice", voice,
        f"--rate={rate}",
        f"--pitch={pitch}",
        "--text", text,
        "--write-media", str(tmp),
    ]
    last_err = None
    for attempt in range(3):
        try:
            subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=60)
            tmp.replace(dst)
            return f"完成：{rel_path} ({dst.stat().st_size} bytes)"
        except Exception as exc:
            last_err = exc
            tmp.unlink(missing_ok=True)
            time.sleep(0.8 * (attempt + 1))
    raise RuntimeError(f"生成失败 {rel_path}: {last_err}")


def resolve_lists(args):
    if args.all:
        presets = json.loads(PRESETS_FILE.read_text("utf-8"))
        return [(HERE / p["file"]).resolve() for p in presets]
    if args.preset:
        presets = {p["id"]: p for p in json.loads(PRESETS_FILE.read_text("utf-8"))}
        if args.preset not in presets:
            sys.exit(f"找不到预设：{args.preset}（可选：{', '.join(presets)}）")
        return [(HERE / presets[args.preset]["file"]).resolve()]
    return [Path(args.list).resolve()]


def main():
    ap = argparse.ArgumentParser(description="生成录音页示范读音 MP3")
    ap.add_argument("--list", default=str(HERE / "list_zh.json"), help="录音清单 JSON")
    ap.add_argument("--preset", default="", help="按 presets.json 中的预设 ID 生成")
    ap.add_argument("--all", action="store_true", help="为全部预设清单生成示范读音")
    ap.add_argument("--out", default=str(HERE / "demos"), help="示范音频根目录")
    ap.add_argument("--workers", type=int, default=5, help="并行数")
    ap.add_argument("--force", action="store_true", help="覆盖已有的示范文件")
    args = ap.parse_args()

    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    base_cmd = find_edge_tts_cmd()

    all_jobs = []
    seen = set()
    for lp in resolve_lists(args):
        cfg = json.loads(lp.read_text("utf-8"))
        for rel, text in collect_jobs(cfg):
            if rel not in seen:
                seen.add(rel)
                all_jobs.append((rel, text))

    print(f"准备检查/生成 {len(all_jobs)} 条示范读音（并发 {args.workers}）...", flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = [pool.submit(synth_one, base_cmd, out_dir, rel, txt, args.force) for rel, txt in all_jobs]
        for f in concurrent.futures.as_completed(futs):
            print(" ", f.result(), flush=True)
    print("GEN_DEMOS_ALL_DONE", flush=True)


if __name__ == "__main__":
    main()
