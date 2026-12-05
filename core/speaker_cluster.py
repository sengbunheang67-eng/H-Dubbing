"""
Speakers: group subtitle lines by the person speaking, then decide male/female ONCE per person.

    1. extract_embeddings()  voice-print of every line (CAM++ in a child process, see speaker_embed.py)
    2. assign_speakers()     cluster the voice-prints -> seg["speaker"] = "A", "B", ...
    3. decide_genders()      vote per speaker (voice pitch + translator context) -> seg["gender"]
    4. make_samples()        short audio clip per speaker for the review dialog

Everything here is numpy / ffmpeg only (no torch, no sklearn: both run in the child process), so it is
safe on worker threads.
If anything fails the caller keeps the old per-line genders.
"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

from utils.ffmpeg_helper import get_ffmpeg_path
from utils.logger import setup_logger
from utils.no_console import console_python

logger = setup_logger("SpeakerCluster")

APP_ROOT = Path(__file__).resolve().parent.parent
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"

CLUSTER_DISTANCE = 0.6     # cosine distance (average linkage); tuned on real drama audio with CAM++
MIN_LINES_FOR_SPEAKER = 2  # a "speaker" heard only once is not grouped
_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


# ---- 1. voice-prints ---------------------------------------------------------------------------
def extract_embeddings(audio_path: Path, segments: list, work_dir: Path):
    """Returns an (N, D) float array (NaN rows = line too short) or None if unavailable."""
    if not segments:
        return None
    work_dir = Path(work_dir)
    wav16 = work_dir / "speakers_16k.wav"
    segs_json = work_dir / "speakers_segs.json"
    out_npy = work_dir / "speakers_emb.npy"
    r = subprocess.run([get_ffmpeg_path(), "-y", "-loglevel", "error", "-i", str(audio_path),
                        "-ac", "1", "-ar", "16000", str(wav16)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       creationflags=_NO_WINDOW)
    if r.returncode != 0 or not wav16.exists():
        logger.warning(f"Speaker audio prep failed: {r.stderr[-300:]}")
        return None
    segs_json.write_text(json.dumps([[float(s.get("start", 0)), float(s.get("end", 0))] for s in segments]),
                         encoding="utf-8")
    device = "cpu"
    try:
        from core.separator import AudioSeparator
        free = AudioSeparator._free_vram_gb()
        if free is not None and free >= 1.5:
            device = "cuda"
    except Exception:
        pass
    cmd = [console_python(), "-m", "core.speaker_embed", "--audio", str(wav16), "--segments", str(segs_json),
           "--out", str(out_npy), "--device", device, "--distance", str(CLUSTER_DISTANCE)]
    try:
        r = subprocess.run(cmd, cwd=str(APP_ROOT), capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=900, creationflags=_NO_WINDOW)
    except subprocess.TimeoutExpired:
        logger.warning("Speaker voice-print extraction timed out")
        return None
    if r.returncode != 0 or not out_npy.exists():
        err = (r.stderr or "").strip().splitlines()
        logger.warning(f"Speaker voice-print extraction failed: {err[-1] if err else r.returncode}")
        return None
    emb = np.load(out_npy)
    if emb.shape[0] != len(segments):
        return None
    try:
        labels = json.loads(out_npy.with_suffix(".labels.json").read_text(encoding="utf-8"))
    except Exception:
        labels = None
    return _Embeddings(emb, labels)


class _Embeddings(np.ndarray):
    """Voice-print array that also carries the cluster labels computed in the child process."""
    def __new__(cls, arr, labels):
        obj = np.asarray(arr).view(cls)
        obj.labels = labels
        return obj

    def __array_finalize__(self, obj):
        self.labels = getattr(obj, "labels", None)


# ---- 2. who speaks which line ------------------------------------------------------------------
def assign_speakers(segments: list, emb) -> int:
    """Sets seg['speaker'] ('A' = most talkative ...) for grouped lines. Returns number of speakers."""
    for s in segments:
        s.pop("speaker", None)
    if emb is None:
        return 0
    labels = getattr(emb, "labels", None)
    if not labels or len(labels) != len(segments):
        return 0
    groups = {}
    for i, lab in enumerate(labels):
        if lab is not None and int(lab) >= 0:
            groups.setdefault(int(lab), []).append(i)
    groups = [g for g in groups.values() if len(g) >= MIN_LINES_FOR_SPEAKER]
    talk = lambda g: sum(_dur(segments[i]) for i in g)
    groups.sort(key=talk, reverse=True)
    for n, g in enumerate(groups[:len(LETTERS)]):
        for i in g:
            segments[i]["speaker"] = LETTERS[n]
    return min(len(groups), len(LETTERS))


def _dur(seg) -> float:
    return max(0.1, float(seg.get("end", 0)) - float(seg.get("start", 0)))


# ---- 3. one gender per speaker -----------------------------------------------------------------
# How a character refers to themselves is the most reliable clue in Chinese dramas.
MALE_SELF_WORDS = ("老子", "老夫", "本王", "小爷", "本少爷", "本大爷", "本公子", "老衲", "贫僧", "洒家", "朕",
                   "本座", "在下", "鄙人", "小生", "爷爷我", "大爷我")
FEMALE_SELF_WORDS = ("老娘", "本姑娘", "姑奶奶", "奴家", "妾身", "臣妾", "本宫", "哀家", "本小姐", "小女子",
                     "本公主", "奴婢", "民女", "本郡主", "姐姐我")


def keyword_gender(text: str):
    """'male' / 'female' when the line contains a gendered self-reference (老子, 老娘 ...), else None."""
    t = text or ""
    m = any(w in t for w in MALE_SELF_WORDS)
    f = any(w in t for w in FEMALE_SELF_WORDS)
    if m and not f:
        return "male"
    if f and not m:
        return "female"
    return None


def tag_keyword_genders(segments: list) -> int:
    """Sets seg['kw_gender'] from the ORIGINAL (Chinese) text. Run before translation."""
    n = 0
    for s in segments:
        g = keyword_gender(s.get("text", ""))
        if g:
            s["kw_gender"] = g
            n += 1
    return n


def _pitch_points(low_hz: float) -> float:
    """
    Points from the speaker's LOW pitch (25th percentile of their lines). Shouting pushes a man's
    voice to 190-250 Hz, so a majority vote over lines fails; but a man still says some lines at
    90-150 Hz, which a woman practically never does.
    """
    if low_hz <= 0:
        return 0.0
    if low_hz <= 135:
        return 3.0
    if low_hz <= 150:
        return 2.0
    if low_hz <= 162:
        return 0.5
    if low_hz >= 205:
        return -3.0
    if low_hz >= 185:
        return -2.0
    if low_hz >= 172:
        return -0.5
    return 0.0


def speaker_table(segments: list) -> list:
    """
    Per-speaker evidence and decision, sorted by letter. Points (+ = male, - = female):
      pitch  : speaker's low pitch            -3 .. +3
      words  : 老子 / 老娘 ... self-references   +-3 each line (max +-6)
      voice  : per-line pitch majority        -1.5 .. +1.5
      llm    : translator's guess majority    -1.5 .. +1.5  (after translation only)
    A speaker is "sure" from |points| >= 2.
    """
    table = {}
    for i, s in enumerate(segments):
        spk = s.get("speaker")
        if not spk:
            continue
        t = table.setdefault(spk, {"lines": [], "seconds": 0.0, "m": 0.0, "f": 0.0, "lm": 0.0, "lf": 0.0,
                                   "kw": 0.0, "pitch": []})
        t["lines"].append(i)
        d = _dur(s)
        t["seconds"] += d
        ac, conf = s.get("acoustic_gender"), float(s.get("gender_confidence", 0.0) or 0.0)
        if ac in ("male", "female"):
            t["m" if ac == "male" else "f"] += d * conf
        llm = s.get("llm_gender")
        if llm in ("male", "female"):
            t["lm" if llm == "male" else "lf"] += d
        kw = s.get("kw_gender")
        if kw in ("male", "female"):
            t["kw"] += 3.0 if kw == "male" else -3.0
        hz = float(s.get("pitch_hz") or 0)
        if hz > 0 and (d >= 0.6 or len(t["pitch"]) == 0):
            t["pitch"].append(hz)
    out = []
    for spk in sorted(table):
        t = table[spk]
        low = float(np.percentile(t["pitch"], 25)) if t["pitch"] else 0.0
        pts_pitch = _pitch_points(low)
        pts_kw = max(-6.0, min(6.0, t["kw"]))
        pts_voice = 1.5 * (t["m"] - t["f"]) / (t["m"] + t["f"]) if (t["m"] + t["f"]) > 0 else 0.0
        pts_llm = 1.5 * (t["lm"] - t["lf"]) / (t["lm"] + t["lf"]) if (t["lm"] + t["lf"]) > 0 else 0.0
        points = pts_pitch + pts_kw + pts_voice + pts_llm
        out.append({
            "speaker": spk,
            "lines": t["lines"],
            "seconds": round(t["seconds"], 1),
            "vote": round(max(-1.0, min(1.0, points / 6.0)), 2),   # +1 = surely male, -1 = surely female
            "points": round(points, 2),
            "why": {"pitch": round(pts_pitch, 1), "words": round(pts_kw, 1),
                    "voice": round(pts_voice, 1), "llm": round(pts_llm, 1)},
            "gender": "male" if points >= 0 else "female",
            "sure": abs(points) >= 2.0,
            "pitch_hz": round(float(np.median(t["pitch"])), 0) if t["pitch"] else 0.0,
            "low_hz": round(low, 0),
        })
    return out


def decide_genders(segments: list, overrides: dict = None) -> list:
    """
    Applies one gender per speaker. `overrides` = {"A": "male", ...} from the review dialog (always
    applied). Without an override a speaker is only forced when the vote is clear; otherwise its
    lines keep their own per-line decision. Returns speaker_table() with the final genders.
    """
    overrides = overrides or {}
    for sg in segments:  # a gendered self-reference beats the per-line pitch guess
        if not sg.get("speaker") and sg.get("kw_gender") in ("male", "female"):
            sg["gender"] = sg["kw_gender"]
    table = speaker_table(segments)
    for row in table:
        g = overrides.get(row["speaker"])
        if g in ("male", "female"):
            row["gender"], row["sure"], row["by_user"] = g, True, True
        if not row["sure"]:
            continue
        for i in row["lines"]:
            segments[i]["gender"] = row["gender"]
    return table


def gender_changes(segments: list) -> int:
    """How many lines the speaker vote changed compared with the per-line decision."""
    return sum(1 for s in segments if s.get("line_gender") in ("male", "female")
               and s.get("gender") in ("male", "female") and s["gender"] != s["line_gender"])


# ---- 4. sample clips for the review dialog -----------------------------------------------------
def make_samples(audio_path: Path, segments: list, table: list, work_dir: Path, max_sec: float = 7.0) -> dict:
    """Builds speaker_<X>.wav (the speaker's longest lines, up to max_sec). Returns {letter: path}."""
    out = {}
    for row in table:
        idx = sorted(row["lines"], key=lambda i: _dur(segments[i]), reverse=True)
        picked, total = [], 0.0
        for i in idx:
            if total >= max_sec:
                break
            picked.append(i)
            total += _dur(segments[i])
        picked.sort()
        if not picked:
            continue
        dst = Path(work_dir) / f"speaker_{row['speaker']}.wav"
        parts = "".join(
            f"[0:a]atrim={float(segments[i]['start']):.3f}:{float(segments[i]['end']):.3f},asetpts=PTS-STARTPTS[a{n}];"
            for n, i in enumerate(picked))
        fc = parts + "".join(f"[a{n}]" for n in range(len(picked))) + f"concat=n={len(picked)}:v=0:a=1[out]"
        r = subprocess.run([get_ffmpeg_path(), "-y", "-loglevel", "error", "-i", str(audio_path),
                            "-filter_complex", fc, "-map", "[out]", "-ac", "1", "-ar", "24000", str(dst)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           creationflags=_NO_WINDOW)
        if r.returncode == 0 and dst.exists():
            out[row["speaker"]] = str(dst)
    return out


# ---- 5. character memory across episodes (one library per series folder) ------------------------
import hashlib
import re
import threading
import time

LIBRARY_DIR = APP_ROOT / "workspace" / "voice_library"
MATCH_SIMILARITY = 0.60   # centroid cosine: same person ~0.73-0.85, different people <= ~0.41 (measured)
MATCH_MARGIN = 0.08       # best match must beat the 2nd best by this much
_LIB_LOCK = threading.Lock()  # several AI workers may finish episodes of one series at once


def speaker_centroids(segments: list, emb) -> dict:
    """{letter: unit voice-print of that speaker in this episode}"""
    out = {}
    if emb is None:
        return out
    groups = {}
    for i, s in enumerate(segments):
        if s.get("speaker") and i < len(emb) and not np.isnan(emb[i, 0]):
            groups.setdefault(s["speaker"], []).append(emb[i])
    for spk, vs in groups.items():
        v = np.mean(vs, axis=0)
        n = float(np.linalg.norm(v))
        if n > 0:
            out[spk] = v / n
    return out


def series_library_path(video_path: Path) -> Path:
    """Episodes of one series normally sit in one folder: one memory file per folder."""
    folder = Path(video_path).resolve().parent
    name = re.sub(r'[<>:"/\\|?*\s\x00-\x1f]+', "_", folder.name).strip("_. ")[:40] or "series"
    h = hashlib.sha1(str(folder).lower().encode("utf-8", "ignore")).hexdigest()[:8]
    return LIBRARY_DIR / f"{name}_{h}.json"


def _load(path: Path) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return {"characters": []}


def _save(path: Path, data: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def match_library(lib_path: Path, centroids: dict) -> dict:
    """{letter: character dict} for speakers recognised from earlier episodes (one-to-one, greedy)."""
    chars = _load(lib_path).get("characters", [])
    if not chars or not centroids:
        return {}
    M = np.array([c["voice"] for c in chars], dtype=np.float32)
    pairs = []
    for spk, v in centroids.items():
        sims = M @ v
        order = np.argsort(-sims)
        best = float(sims[order[0]])
        second = float(sims[order[1]]) if len(order) > 1 else -1.0
        if best >= MATCH_SIMILARITY and best - second >= MATCH_MARGIN:
            pairs.append((best, spk, int(order[0])))
    out, used = {}, set()
    for sim, spk, ci in sorted(pairs, reverse=True):
        if spk in out or ci in used:
            continue
        used.add(ci)
        out[spk] = dict(chars[ci], similarity=round(sim, 2))
    return out


def library_overrides(known: dict) -> dict:
    """Genders the user confirmed in earlier episodes are applied without asking again."""
    return {spk: c["gender"] for spk, c in known.items() if c.get("confirmed") and c.get("gender") in ("male", "female")}


def update_library(lib_path: Path, table: list, centroids: dict, known: dict, names: dict = None, episode: str = ""):
    """
    Saves what this episode taught us. Only speakers with a clear vote or a user decision are kept,
    so a mixed-up voice group never pollutes the memory.
    """
    names = names or {}
    with _LIB_LOCK:
        data = _load(lib_path)
        chars = data.setdefault("characters", [])
        by_id = {c["id"]: c for c in chars}
        for row in table:
            spk = row["speaker"]
            v = centroids.get(spk)
            if v is None or not (row.get("sure") or row.get("by_user")):
                continue
            n_new = len(row["lines"])
            k = known.get(spk)
            c = by_id.get(k["id"]) if k else None
            if c is None:
                c = {"id": (max([x["id"] for x in chars], default=0) + 1), "name": "", "gender": row["gender"],
                     "confirmed": False, "lines": 0, "episodes": [], "voice": []}
                chars.append(c)
                by_id[c["id"]] = c
                old, n_old = v, 0
            else:
                old, n_old = np.array(c["voice"], dtype=np.float32), int(c.get("lines", 0))
            w_old = min(n_old, 200)  # keep adapting slowly; old episodes never fully dominate
            nv = (old * w_old + v * n_new) / max(1, w_old + n_new)
            nv = nv / max(1e-9, float(np.linalg.norm(nv)))
            c["voice"] = [round(float(x), 5) for x in nv]
            c["lines"] = n_old + n_new
            if row.get("by_user") or not c.get("confirmed"):
                c["gender"] = row["gender"]
            if row.get("by_user"):
                c["confirmed"] = True
            if names.get(spk) is not None:
                c["name"] = names[spk].strip()[:40]
            if episode and episode not in c["episodes"]:
                c["episodes"] = (c["episodes"] + [episode])[-50:]
            c["updated"] = time.strftime("%Y-%m-%d %H:%M")
        _save(lib_path, data)


def clear_all_libraries() -> int:
    n = 0
    if LIBRARY_DIR.exists():
        for f in LIBRARY_DIR.glob("*.json"):
            try:
                f.unlink()
                n += 1
            except Exception:
                pass
    return n
