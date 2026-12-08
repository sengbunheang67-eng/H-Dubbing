"""
Khmer Story Title & Video Recap Generator
Function: វីដេអូ → ចំណងជើងរឿង → ភាសាខ្មែរ ដោយប្រើ Key តែមួយ (Nisay AI)
Generates:
1. Catchy Khmer Title (ចំណងជើងរឿងទាក់ទាញ)
2. Engaging Story Hook / Summary (សេចក្តីសង្ខេបសាច់រឿង)
3. Social Media Hashtags
"""
import os
import json
import urllib.request
from pathlib import Path
from config.settings import NISAY_API_KEY, NISAY_API_BASE, NISAY_DEFAULT_MODEL, resolve_nisay_model
from utils.logger import setup_logger

logger = setup_logger("RecapGenerator")

class StoryRecapGenerator:
    def __init__(
        self, 
        api_key: str = None, 
        base_url: str = None, 
        model_name: str = NISAY_DEFAULT_MODEL
    ):
        self.api_key = api_key or os.getenv("NISAY_API_KEY", "") or NISAY_API_KEY
        self.base_url = base_url or os.getenv("NISAY_API_BASE", "") or NISAY_API_BASE
        self.model_name = resolve_nisay_model(model_name)

    def generate_recap(
        self, 
        segments: list, 
        video_name: str, 
        output_dir: Path = None
    ) -> dict:
        """
        Analyzes transcribed text and generates a catchy Khmer title and story recap.
        """
        if not segments:
            return {"title": video_name, "summary": "គ្មានអត្ថបទសន្ទនា", "hashtags": ""}

        # Extract dialogue summary
        full_dialogue = " ".join([seg.get("text", "") for seg in segments[:30]])
        if len(full_dialogue) > 2500:
            full_dialogue = full_dialogue[:2500] + "..."

        prompt = (
            "អ្នកគឺជាអ្នកនិពន្ធសាច់រឿង និងបង្កើតចំណងជើងវីដេអូសម្រាប់ TikTok, Reels, និង YouTube ដ៏ជំនាញ។\n"
            f"ខាងក្រោមជាសម្រង់សំឡេងសន្ទនានៅក្នុងវីដេអូ (ឈ្មោះឯកសារ: {video_name})៖\n"
            f"\"{full_dialogue}\"\n\n"
            "សូមវិភាគសាច់រឿងខាងលើ រួចបង្កើតជាទម្រង់ JSON ដូចខាងក្រោម (ជាភាសាខ្មែរទាំងអស់)៖\n"
            "{\n"
            "  \"title\": \"ចំណងជើងរឿងជាភាសាខ្មែរដ៏ទាក់ទាញ ចាប់អារម្មណ៍ខ្លាំង (មានសញ្ញា «...»)\",\n"
            "  \"hook_summary\": \"សេចក្តីសង្ខេបសាច់រឿងខ្លី ២ ទៅ ៣ ឃ្លា បែបចង់ដឹងសាច់រឿងបន្ត (Story Hook)\",\n"
            "  \"hashtags\": \"#រឿងសម្រាយ #វីដេអូបកប្រែ #HDubbing #ភាពយន្ត\"\n"
            "}\n"
            "ចំណាំ៖ ផ្ដល់ចម្លើយជា JSON សុទ្ធ ដោយគ្មានសរសេរអក្សរបន្ថែមក្រៅពី JSON ឡើយ។"
        )

        endpoint = f"{self.base_url.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "application/json"
        }

        payload = {
            "model": self.model_name,
            "messages": [
                {"role": "user", "content": prompt}
            ],
            "temperature": 0.4
        }

        recap_data = {
            "title": f"«រឿង {video_name}»",
            "hook_summary": "វីដេអូបកប្រែ និងបញ្ចូលសំឡេងជាភាសាខ្មែរ។",
            "hashtags": "#HDubbing #រឿងសម្រាយ"
        }

        raw_content = ""
        try:
            from openai import OpenAI
            client = OpenAI(base_url=self.base_url, api_key=self.api_key, timeout=45.0)
            chat_resp = client.chat.completions.create(
                model=self.model_name,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.4
            )
            raw_content = chat_resp.choices[0].message.content.strip()
        except Exception as oe:
            logger.warning(f"Recap OpenAI SDK error ({oe}). Trying direct HTTP...")
            try:
                req = urllib.request.Request(endpoint, data=json.dumps(payload).encode("utf-8"), headers=headers)
                with urllib.request.urlopen(req, timeout=30) as resp:
                    res = json.loads(resp.read().decode("utf-8"))
                    raw_content = res["choices"][0]["message"]["content"].strip()
            except Exception as e:
                logger.error(f"Recap HTTP error: {e}")

        if raw_content:
            try:
                # Clean markdown JSON wraps
                if raw_content.startswith("```json"):
                    raw_content = raw_content[7:]
                elif raw_content.startswith("```"):
                    raw_content = raw_content[3:]
                if raw_content.endswith("```"):
                    raw_content = raw_content[:-3]
                raw_content = raw_content.strip()

                parsed = json.loads(raw_content)
                recap_data["title"] = parsed.get("title", recap_data["title"])
                recap_data["hook_summary"] = parsed.get("hook_summary", recap_data["hook_summary"])
                recap_data["hashtags"] = parsed.get("hashtags", recap_data["hashtags"])
                logger.info(f"Generated Khmer Title: {recap_data['title']}")
            except Exception as e:
                logger.warning(f"Error parsing Khmer story recap JSON: {e}")

        # Save to file if output_dir provided
        if output_dir:
            output_dir.mkdir(parents=True, exist_ok=True)
            stem = Path(video_name).stem
            txt_path = output_dir / f"{stem}_recap.txt"
            json_path = output_dir / f"{stem}_recap.json"

            with open(txt_path, "w", encoding="utf-8") as f:
                f.write(f"🎬 {recap_data['title']}\n\n")
                f.write(f"📝 សេចក្តីសង្ខេប៖\n{recap_data['hook_summary']}\n\n")
                f.write(f"🏷️ Hashtags:\n{recap_data['hashtags']}\n")

            with open(json_path, "w", encoding="utf-8") as f:
                json.dump(recap_data, f, ensure_ascii=False, indent=2)

        return recap_data
