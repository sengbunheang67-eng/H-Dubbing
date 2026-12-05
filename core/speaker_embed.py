"""
Speaker voice-print extractor (runs as a SEPARATE PROCESS, like Demucs).

    python -m core.speaker_embed --audio vocals16k.wav --segments segs.json --out emb.npy [--device cpu|cuda]

segs.json : [[start_sec, end_sec], ...]
emb.npy   : float32 array (N, 192), L2-normalized; rows of NaN for lines too short to judge.
emb.labels.json : cluster label per line (-1 = no voice-print), computed here too so the app process
                  never loads sklearn (its native runtime crashed the app at exit next to Qt + torch).

Model: CAM++ (iic/speech_campplus_sv_zh-cn_16k-common, 28 MB) trained on ~200k Chinese speakers,
via FunASR. Torch is only ever touched inside this child process: calling torch/CUDA from the
app's worker threads crashed the app before (see core/separator.py).
"""
import argparse
import json
import os
import sys

MODEL_ID = "iic/speech_campplus_sv_zh-cn_16k-common"
SR = 16000
MIN_SEC = 0.45
MAX_SEC = 10.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--audio", required=True)
    ap.add_argument("--segments", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--distance", type=float, default=0.6)
    a = ap.parse_args()

    import numpy as np
    import soundfile as sf
    import torch
    from funasr import AutoModel

    wav, sr = sf.read(a.audio, dtype="float32", always_2d=False)
    if wav.ndim > 1:
        wav = wav.mean(axis=1)
    if sr != SR:
        raise SystemExit(f"expected {SR} Hz mono audio, got {sr}")
    with open(a.segments, "r", encoding="utf-8") as f:
        segs = json.load(f)

    device = "cuda" if a.device == "cuda" and torch.cuda.is_available() else "cpu"
    model = AutoModel(model=MODEL_ID, disable_update=True, disable_pbar=True, disable_log=True, device=device)

    out = None
    for i, (s, e) in enumerate(segs):
        s, e = max(0.0, float(s)), float(e)
        if e - s < MIN_SEC:
            continue
        if e - s > MAX_SEC:
            mid = (s + e) / 2
            s, e = mid - MAX_SEC / 2, mid + MAX_SEC / 2
        chunk = wav[int(s * SR):int(e * SR)]
        if len(chunk) < int(MIN_SEC * SR) or float(np.abs(chunk).max(initial=0.0)) < 1e-3:
            continue
        res = model.generate(input=chunk, disable_pbar=True)
        emb = np.asarray(res[0]["spk_embedding"].detach().cpu().float()).reshape(-1)
        if out is None:
            out = np.full((len(segs), emb.shape[0]), np.nan, dtype=np.float32)
        n = float(np.linalg.norm(emb))
        if n > 0:
            out[i] = emb / n
    if out is None:
        out = np.full((len(segs), 192), np.nan, dtype=np.float32)
    np.save(a.out, out)

    labels = [-1] * len(segs)
    valid = [i for i in range(len(segs)) if not np.isnan(out[i, 0])]
    if len(valid) >= 2:
        from sklearn.cluster import AgglomerativeClustering
        lab = AgglomerativeClustering(n_clusters=None, metric="cosine", linkage="average",
                                      distance_threshold=a.distance).fit_predict(out[valid])
        for i, l in zip(valid, lab):
            labels[i] = int(l)
    with open(a.out[:-4] + ".labels.json" if a.out.endswith(".npy") else a.out + ".labels.json", "w") as f:
        json.dump(labels, f)
    print(f"OK {int((~np.isnan(out[:, 0])).sum())}/{len(segs)}")


if __name__ == "__main__":
    os.environ.setdefault("MODELSCOPE_LOG_LEVEL", "40")
    try:
        main()
    except Exception as e:  # report and fail; the app falls back to per-line gender
        print(f"ERROR {type(e).__name__}: {e}", file=sys.stderr)
        sys.exit(1)
