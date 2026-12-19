"""
Translation Engine supporting Nisay Store AI Gateway, Gemini API, and Deep-translator
Translates subtitle segments into natural, spoken Khmer while preserving SRT timestamps.
Features:
- Character Speaker Gender Detection (ប្រុស Male / ស្រី Female)
- Multi-Voice tag preservation
- Robust SRT Parsing
"""
import os
import re
import json
import time
import urllib.request
import urllib.error
from pathlib import Path
from config.settings import (
    NISAY_API_KEY, NISAY_API_BASE, GEMINI_API_KEY,
    NISAY_TRANSLATION_MODELS, NISAY_DEFAULT_MODEL, resolve_nisay_model,
)
from utils.logger import setup_logger

logger = setup_logger("ContentTranslator")

BROWSER_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

NISAY_RETRY_WAITS = (0, 10, 30, 60)   # seconds before each round over all models


class ContentTranslator:
    def __init__(
        self, 
        api_key: str = None, 
        model_name: str = NISAY_DEFAULT_MODEL,
        api_base: str = None
    ):
        self.nisay_key = os.getenv("NISAY_API_KEY", "") or NISAY_API_KEY
        self.nisay_base = api_base or os.getenv("NISAY_API_BASE", "") or NISAY_API_BASE
        self.gemini_key = os.getenv("GEMINI_API_KEY", "") or GEMINI_API_KEY
        self.api_key = api_key or self.nisay_key or self.gemini_key
        self.model_name = model_name or NISAY_DEFAULT_MODEL

    @staticmethod
    def is_khmer_text(text: str) -> bool:
        """Checks if the text contains Khmer Unicode characters"""
        return any('\u1780' <= c <= '\u17FF' for c in text)

    def translate_segments(
        self, 
        segments: list, 
        target_lang: str = "km", 
        khmer_srt_path: Path = None
    ) -> list:
        """
        Translates subtitle segments to natural Khmer in safe chunks.
        Priority:
        1. Nisay Store API (if nisay- key or Nisay model selected)
        2. Google Gemini API
        3. Deep-translator fallback
        """
        if not segments:
            return []

        logger.info(f"Translating {len(segments)} segments to {target_lang} using {self.model_name}...")

        translated_segments = []
        success = False
        self.last_engine = ""       # which engine produced the final text (nisay / gemini / deep-translator)
        self.last_khmer_ratio = 0.0

        # 1. Try Nisay Store API Gateway
        if (self.api_key and ("nisay-" in self.api_key or "api.nisay.store" in self.nisay_base)) or self.model_name in NISAY_TRANSLATION_MODELS:
            try:
                translated_segments = self._translate_with_nisay(segments, target_lang)
                # Verify that it produced real Khmer text
                khmer_count = sum(1 for s in translated_segments if self.is_khmer_text(s.get("text", "")))
                if khmer_count >= max(1, int(len(segments) * 0.35)):
                    success = True
                    self.last_engine = "nisay"
                    logger.info(f"Successfully translated {len(translated_segments)} segments via Nisay Store API ({khmer_count} Khmer lines).")
                else:
                    logger.warning(f"Nisay output contained insufficient Khmer ({khmer_count}/{len(segments)}). Trying alternate engines.")
            except Exception as e:
                logger.warning(f"Nisay translation error: {e}. Trying alternate engines.")

        # 2. Try Google Gemini Direct API
        if not success and self.gemini_key and not self.gemini_key.startswith("nisay-") and self.gemini_key != "your_gemini_api_key_here":
            try:
                translated_segments = self._translate_with_gemini(segments, target_lang)
                khmer_count = sum(1 for s in translated_segments if self.is_khmer_text(s.get("text", "")))
                if khmer_count >= max(1, int(len(segments) * 0.35)):
                    success = True
                    self.last_engine = "gemini"
                    logger.info("Successfully translated segments via Google Gemini API.")
            except Exception as e:
                logger.warning(f"Google Gemini direct error: {e}.")

        # 3. Fallback to Deep-translator
        if not success:
            logger.info("Falling back to Deep-translator.")
            translated_segments = self._translate_with_deep_translator(segments, target_lang)
            self.last_engine = "deep-translator"

        if translated_segments:
            k = sum(1 for s in translated_segments if self.is_khmer_text(s.get("text", "")))
            self.last_khmer_ratio = k / max(1, len(translated_segments))

        if khmer_srt_path:
            self.save_srt(translated_segments, khmer_srt_path)

        return translated_segments

    def _build_chunk_prompt_input(self, segments: list, prev_context: list = None) -> str:
        """Builds SRT chunk input with read-only previous context and per-line duration hints."""
        parts = []
        if prev_context:
            parts.append("=== PREVIOUS CONTEXT (DO NOT INCLUDE IN OUTPUT, FOR STORY/PRONOUN CONSISTENCY ONLY) ===")
            for c in prev_context[-4:]:
                g_tag = "[ប្រុស]" if c.get("gender") == "male" else ("[ស្រី]" if c.get("gender") == "female" else "")
                parts.append(f"#{c['index']} {g_tag} {c.get('text', '')}")
            parts.append("")
        parts.append("=== TRANSLATE ONLY THE FOLLOWING SRT SEGMENTS ===")
        for seg in segments:
            dur = max(0.3, float(seg.get("duration") or (float(seg.get("end", 0)) - float(seg.get("start", 0))) or 1.5))
            ac_g = seg.get("acoustic_gender", "unknown")
            ac_hz = seg.get("pitch_hz", 0.0)
            ac_conf = float(seg.get("gender_confidence", 0.0) or 0.0)
            if ac_g == "male" and ac_conf >= 0.55:
                v_hint = f"VOICE=Male~{int(round(ac_hz))}Hz"
            elif ac_g == "female" and ac_conf >= 0.55:
                v_hint = f"VOICE=Female~{int(round(ac_hz))}Hz"
            else:
                v_hint = "VOICE=Unknown"
            # Character-level decision (voice-print group + low pitch + 老子-words) beats one line's pitch:
            # a shouting man reads as ~200 Hz on that line alone.
            char_g = seg.get("kw_gender") or seg.get("speaker_gender")
            if char_g in ("male", "female"):
                v_hint = "VOICE=Male" if char_g == "male" else "VOICE=Female"
            if seg.get("speaker"):
                # same letter = same person (from voice-prints): keep their gender & pronouns consistent
                v_hint += f" SPK={seg['speaker']}"
            parts.append(
                f"{seg['index']}\n"
                f"{seg['start_srt']} --> {seg['end_srt']}\n"
                f"[{dur:.1f}s | {v_hint}] {seg['text']}\n"
            )
        return "\n".join(parts)

    def _merge_parsed_chunk(self, segments: list, parsed_segments: list) -> list:
        """
        Strictly aligns parsed translations by exact segment index, preserves all original
        timestamps/durations, fuses acoustic voice pitch with LLM dialogue gender,
        and repairs any dropped/untranslated lines via GoogleTranslator fallback.
        """
        lookup = {s["index"]: s for s in parsed_segments}
        results = []
        missing_indices = []

        for pos, seg in enumerate(segments):
            c = dict(seg)
            matched = lookup.get(seg["index"])
            if matched is None and len(parsed_segments) == len(segments):
                cand = parsed_segments[pos]
                if cand.get("text"):
                    matched = cand

            ac_gender = seg.get("acoustic_gender", "unknown")
            ac_conf = float(seg.get("gender_confidence", 0.0) or 0.0)
            llm_gender = "auto"

            if matched and matched.get("text", "").strip():
                # Strip accidental echoed metadata hints like [2.3s | VOICE=Male~120Hz] or [2.3s]
                clean_km = re.sub(
                    r'^\[\d+(?:\.\d+)?s(?:\s*\|\s*VOICE=[^\]]+)?\]\s*',
                    '',
                    matched["text"].strip(),
                ).strip()
                c["text"] = clean_km
                llm_gender = matched.get("gender", "auto")
                c["llm_gender"] = llm_gender
                c["raw_text"] = matched.get("raw_text", clean_km)
            else:
                missing_indices.append(pos)

            # Hybrid Speaker Gender Decision:
            # 1) High-confidence acoustic pitch from real actor audio beats blind text guessing
            # 2) Otherwise use LLM conversational/pronoun context if detected
            # 3) Fallback to weak acoustic prior or 'auto'
            char_g = seg.get("kw_gender") or seg.get("speaker_gender")
            if char_g in ("male", "female"):
                final_gender = char_g
            elif ac_gender in ("male", "female") and ac_conf >= 0.68:
                final_gender = ac_gender
            elif llm_gender in ("male", "female"):
                final_gender = llm_gender
            elif ac_gender in ("male", "female"):
                final_gender = ac_gender
            else:
                final_gender = "auto"
            c["gender"] = final_gender
            c["line_gender"] = final_gender  # per-line decision, before the per-speaker vote
            results.append(c)

        # Repair any dropped or un-translated lines individually so nothing speaks out of order
        if missing_indices:
            try:
                from deep_translator import GoogleTranslator
                gt = GoogleTranslator(source="auto", target="km")
            except Exception:
                gt = None
            for pos in missing_indices:
                orig_txt = results[pos].get("text", "").strip()
                if orig_txt and not self.is_khmer_text(orig_txt) and gt:
                    try:
                        results[pos]["text"] = gt.translate(orig_txt)
                    except Exception:
                        pass
        return results

    def _translate_with_nisay(self, segments: list, target_lang: str) -> list:
        """Translates via Nisay Store in chunks of 12 segments with rolling story context"""
        batch_size = 12
        all_translated = []

        total_chunks = (len(segments) + batch_size - 1) // batch_size
        for chunk_idx, i in enumerate(range(0, len(segments), batch_size), start=1):
            chunk = segments[i:i + batch_size]
            prev_ctx = all_translated[-4:] if all_translated else []
            logger.info(f"Translating chunk {chunk_idx}/{total_chunks} (indices {chunk[0]['index']}..{chunk[-1]['index']})...")
            chunk_res = self._translate_nisay_chunk(chunk, target_lang, prev_context=prev_ctx)
            all_translated.extend(chunk_res)

        return all_translated

    def _request_nisay_once(self, endpoint, headers, payload, active_key) -> str:
        """One request to one model: OpenAI SDK first, plain HTTP if the SDK itself fails."""
        try:
            from openai import OpenAI
            client = OpenAI(base_url=self.nisay_base, api_key=active_key, timeout=75.0, max_retries=0)
            resp = client.chat.completions.create(model=payload["model"], temperature=payload["temperature"],
                                                  messages=payload["messages"])
            return resp.choices[0].message.content or ""
        except Exception as oe:
            if getattr(oe, "status_code", None) is not None:
                raise  # the server answered with an error: asking again over plain HTTP changes nothing
            if "Timeout" in type(oe).__name__:
                raise  # no answer in 75 s: a second 75 s wait on the same busy model only doubles the delay
            logger.warning(f"OpenAI SDK error ({oe}). Trying direct HTTP request...")
            req = urllib.request.Request(endpoint, data=json.dumps(payload).encode("utf-8"), headers=headers)
            with urllib.request.urlopen(req, timeout=75) as response:
                return json.loads(response.read().decode("utf-8"))["choices"][0]["message"]["content"] or ""

    def _request_nisay_with_retry(self, endpoint, headers, payload, active_key) -> str:
        """
        "503 model temporarily unavailable" used to give up after ~30 s and leave the episode in Chinese.
        Try the chosen model, then the other Nisay models, then wait and go round again.
        """
        models = [payload["model"]] + [m for m in NISAY_TRANSLATION_MODELS if m != payload["model"]]
        last_error = RuntimeError("Nisay returned an empty answer")
        for round_no, wait in enumerate(NISAY_RETRY_WAITS):
            if wait:
                logger.info(f"Nisay busy, waiting {wait}s before retry round {round_no + 1}...")
                time.sleep(wait)
            for model in models:
                try:
                    text = self._request_nisay_once(endpoint, headers, dict(payload, model=model), active_key)
                    # a refusal or chatty answer is not a translation: ask the next model
                    if text and any(self.is_khmer_text(s["text"]) for s in self._parse_srt(text)):
                        if model != payload["model"]:
                            logger.warning(f"{payload['model']} unavailable: translated with {model} instead")
                        return text
                    last_error = RuntimeError(f"Nisay {model} returned no Khmer subtitles")
                    logger.warning(str(last_error))
                except Exception as e:
                    last_error = e
                    code = getattr(e, "status_code", None) or getattr(e, "code", None)
                    logger.warning(f"Nisay {model} error: {e}")
                    if code in (401, 402, 403):
                        raise  # key / balance problem: retrying cannot help
        raise last_error

    def _translate_nisay_chunk(self, segments: list, target_lang: str, prev_context: list = None) -> list:
        """Translates a single chunk of segments via Nisay API"""
        srt_input = self._build_chunk_prompt_input(segments, prev_context=prev_context)

        endpoint = f"{self.nisay_base.rstrip('/')}/chat/completions"
        active_key = self.nisay_key if self.nisay_key.startswith("nisay-") else self.api_key

        model = resolve_nisay_model(self.model_name)

        headers = {
            "Authorization": f"Bearer {active_key}",
            "Content-Type": "application/json",
            "User-Agent": BROWSER_USER_AGENT,
            "Accept": "application/json"
        }

        system_prompt = (
            "You are an expert film dubbing director and translator for Khmer.\n"
            "Translate the given SRT dialogue segments into natural, conversational, fluent spoken Khmer suitable for movie voiceover dubbing.\n"
            "CRITICAL DUBBING & TIMING RULES:\n"
            "1. STORY CONSISTENCY: Use the PREVIOUS CONTEXT (if provided) so pronouns (បង/អូន/ខ្ញុំ/លោក/នាង), character names, and plot meaning flow accurately with the scene.\n"
            "2. DURATION MATCHING: Each input line shows its exact speaking window `[X.Xs]`. Keep the Khmer spoken translation CONCISE (~3-4 Khmer words per second) so the voice finishes inside `[X.Xs]` without lagging into the next scene! Do NOT include `[X.Xs]` in your output.\n"
            "3. STRICT 1-TO-1 ALIGNMENT: NEVER merge two lines together, split a line, skip an index, or shift dialogue from one index to another. Every input index MUST appear in the exact same order with its exact timestamp.\n"
            "4. SPEAKER GENDER DETECTION: Each segment may include `[VOICE=Male~Hz]` or `[VOICE=Female~Hz]` measured from the actual actor's audio pitch. `SPK=A`, `SPK=B`... marks lines spoken by the same person (identified by voice-print): one SPK letter is one character, so keep that character's gender and pronouns the same on all of their lines. Respect that acoustic voice gender unless clear dialogue context shows otherwise, and prefix EVERY line with `[ប្រុស]` (Male) or `[ស្រី]` (Female) — and do NOT include `[... | VOICE=...]` in your output.\n"
            "5. OUTPUT FORMAT: Return ONLY raw SRT blocks for the segments under 'TRANSLATE ONLY THE FOLLOWING SRT SEGMENTS' without markdown code blocks.\n"
            "   Example:\n"
            "   1\n"
            "   00:00:01,000 --> 00:00:03,500\n"
            "   [ប្រុស] ឈប់នៅត្រង់ហ្នឹងភ្លាម!\n"
        )

        payload = {
            "model": model,
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": srt_input}
            ]
        }

        raw_text = self._request_nisay_with_retry(endpoint, headers, payload, active_key)

        parsed_segments = self._parse_srt(raw_text)
        return self._merge_parsed_chunk(segments, parsed_segments)

    def _translate_with_gemini(self, segments: list, target_lang: str) -> list:
        """Translates via Google Gemini REST API in safe chunks of 12 segments with story context"""
        batch_size = 12
        all_translated = []

        for i in range(0, len(segments), batch_size):
            chunk = segments[i:i + batch_size]
            prev_ctx = all_translated[-4:] if all_translated else []
            chunk_res = self._translate_gemini_chunk(chunk, target_lang, prev_context=prev_ctx)
            all_translated.extend(chunk_res)

        return all_translated

    def _translate_gemini_chunk(self, segments: list, target_lang: str, prev_context: list = None) -> list:
        """Translates a single chunk via Google Gemini REST API"""
        srt_input = self._build_chunk_prompt_input(segments, prev_context=prev_context)

        prompt = (
            "You are an expert film dubbing director and translator specializing in foreign to Khmer translation.\n"
            "Translate the following SRT segments into natural, conversational, fluent spoken Khmer suitable for movie dubbing.\n"
            "CRITICAL INSTRUCTIONS:\n"
            "1. STORY CONSISTENCY: Use PREVIOUS CONTEXT (if given) to keep pronouns, names, and plot coherent, but do NOT include PREVIOUS CONTEXT in your output.\n"
            "2. DURATION MATCHING: Respect each segment's `[X.Xs]` duration hint by keeping the Khmer concise and natural so spoken dubbing matches scene timing. Do NOT output `[X.Xs]`.\n"
            "3. STRICT 1-TO-1 ALIGNMENT: Keep every subtitle index number and timestamp EXACTLY identical; never merge or shift lines.\n"
            "4. SPEAKER GENDER: Respect any `[VOICE=Male...]` / `[VOICE=Female...]` acoustic pitch hint alongside dialogue context, and prefix each line with `[ប្រុស]` (Male) or `[ស្រី]` (Female) without echoing `[... | VOICE=...]`.\n"
            "5. Return ONLY the translated SRT text without any markdown formatting or commentary.\n\n"
            f"{srt_input}"
        )

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model_name}:generateContent?key={self.gemini_key}"
        data = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.2}
        }
        headers = {"Content-Type": "application/json", "User-Agent": BROWSER_USER_AGENT}
        req = urllib.request.Request(url, data=json.dumps(data).encode("utf-8"), headers=headers)
        
        with urllib.request.urlopen(req, timeout=60) as response:
            res_data = json.loads(response.read().decode("utf-8"))
            raw_text = res_data["candidates"][0]["content"]["parts"][0]["text"]

        parsed_segments = self._parse_srt(raw_text)
        return self._merge_parsed_chunk(segments, parsed_segments)

    def _translate_with_deep_translator(self, segments: list, target_lang: str) -> list:
        try:
            from deep_translator import GoogleTranslator
            translator = GoogleTranslator(source="auto", target="km")
        except Exception:
            translator = None

        translated_segments = []
        for seg in segments:
            copy_seg = dict(seg)
            original_text = seg["text"].strip()
            if translator and original_text:
                try:
                    km_text = translator.translate(original_text)
                    copy_seg["text"] = km_text
                except Exception:
                    copy_seg["text"] = original_text
            ac_g = seg.get("acoustic_gender", "unknown")
            copy_seg["gender"] = ac_g if ac_g in ("male", "female") else "auto"
            translated_segments.append(copy_seg)
        return translated_segments

    @staticmethod
    def _parse_srt(srt_text: str) -> list:
        # Strip code blocks if present
        cleaned = srt_text.strip()
        if cleaned.startswith("```srt"):
            cleaned = cleaned[6:]
        elif cleaned.startswith("```"):
            cleaned = cleaned[3:]
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3]
        cleaned = cleaned.strip()

        pattern = re.compile(
            r'(\d+)\s*\n\s*(\d{2}:\d{2}:\d{2}[,\.]\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2}[,\.]\d{3})\s*\n(.*?)(?=(?:\n\s*\d+\s*\n\s*\d{2}:\d{2}:\d{2}|$))', 
            re.DOTALL
        )
        matches = pattern.findall(cleaned)
        segments = []
        for m in matches:
            idx_str, start_str, end_str, raw_text = m
            raw_text = raw_text.strip()
            # Detect Character Gender
            gender = "male" if ("[ប្រុស]" in raw_text or "[Male]" in raw_text) else ("female" if ("[ស្រី]" in raw_text or "[Female]" in raw_text) else "auto")
            clean_text = raw_text.replace("[ប្រុស]", "").replace("[ស្រី]", "").replace("[Male]", "").replace("[Female]", "").strip()
            clean_text = " ".join([l.strip() for l in clean_text.splitlines() if l.strip()])
            segments.append({
                "index": int(idx_str),
                "start_srt": start_str.strip(),
                "end_srt": end_str.strip(),
                "text": clean_text,
                "gender": gender,
                "raw_text": raw_text
            })

        # Fallback to block split if regex found nothing
        if not segments:
            blocks = cleaned.replace("\r\n", "\n").split("\n\n")
            for block in blocks:
                lines = [l.strip() for l in block.split("\n") if l.strip()]
                if len(lines) >= 3 and "-->" in lines[1]:
                    try:
                        idx = int(lines[0])
                        times = lines[1].split("-->")
                        text_part = " ".join(lines[2:]).strip()
                        gender = "male" if ("[ប្រុស]" in text_part or "[Male]" in text_part) else ("female" if ("[ស្រី]" in text_part or "[Female]" in text_part) else "auto")
                        clean_text = text_part.replace("[ប្រុស]", "").replace("[ស្រី]", "").strip()
                        segments.append({
                            "index": idx,
                            "start_srt": times[0].strip(),
                            "end_srt": times[1].strip(),
                            "text": clean_text,
                            "gender": gender,
                            "raw_text": text_part
                        })
                    except Exception:
                        pass
        return segments

    @staticmethod
    def save_srt(segments: list, output_path: Path):
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            for seg in segments:
                gender_tag = ""
                if seg.get("gender") == "male":
                    gender_tag = "[ប្រុស] "
                elif seg.get("gender") == "female":
                    gender_tag = "[ស្រី] "
                f.write(f"{seg['index']}\n")
                f.write(f"{seg['start_srt']} --> {seg['end_srt']}\n")
                f.write(f"{gender_tag}{seg['text']}\n\n")
