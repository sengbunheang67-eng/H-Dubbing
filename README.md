# H Dubbing (ស្ទូឌីយោបកប្រែ និងបញ្ចូលសំឡេងស្វ័យប្រវត្តិ)

កម្មវិធី Desktop សម្រាប់ធ្វើស្វ័យប្រវត្តិកម្មកាត់ត បកប្រែ និងបញ្ចូលសំឡេងនិយាយជាភាសាខ្មែរ (Khmer AI Dubbing)។

👨‍💻 **បង្កើតដោយ៖ សេង ប៊ុនហៀង (Seng Bunheang)**

---

## 📁 រចនាសម្ព័ន្ធគម្រោង (Project Structure)

```text
H Dubbing/
├── ffmpeg.exe                  # FFmpeg binary (សម្រាប់បម្លែង និងកាត់ត Media)
├── requirements.txt            # បញ្ជីបណ្ណាល័យ Python (Dependencies)
├── .env.example                # គំរូកំណត់ API Key (Gemini API, etc.)
├── .gitignore                  # បញ្ជីឯកសារដែលមិនត្រូវបញ្ចូលក្នុង Git
├── README.md                   # ឯកសារណែនាំ
├── main.py                     # ចំណុចចាប់ផ្ដើមដំណើរការកម្មវិធី (Entry Point)
│
├── config/                     # ការកំណត់ Settings និង Constants របស់កម្មវិធី
│   ├── __init__.py
│   └── settings.py
│
├── core/                       # ម៉ាស៊ីនដំណើរការ Dubbing សំខាន់ៗ (Core Engines)
│   ├── __init__.py
│   ├── separator.py            # បំបែកសំឡេងមនុស្ស និងភ្លេង (Demucs Vocal Isolation)
│   ├── transcriber.py          # បម្លែងសំឡេងទៅជាអក្សរ (Faster-Whisper / Whisper STT)
│   ├── translator.py           # បកប្រែភាសា (Gemini API & Deep-translator)
│   ├── tts_engine.py           # បង្កើតសំឡេងខ្មែរ (Edge-TTS: Piseth, Sreymom)
│   └── video_processor.py      # បញ្ចូលសំឡេង និងកាត់តវីដេអូឡើងវិញ (FFmpeg Integration)
│
├── ui/                         # ចំណុចប្រទាក់អ្នកប្រើប្រាស់ (PyQt6 UI)
│   ├── __init__.py
│   ├── main_window.py          # បង្អួចកម្មវិធីចម្បង
│   ├── components/             # សមាសភាគ UI តូចៗ
│   │   ├── __init__.py
│   │   └── status_bar.py       # របារបង្ហាញស្ថានភាពម៉ាស៊ីន CPU, GPU, RAM
│   ├── styles/                 # ការតុបតែងស្ទីល (QSS Theme)
│   │   └── theme.qss
│   └── resources/              # រូបភាព និង Icons
│
├── utils/                      # ឧបករណ៍ជំនួយ (Utility Functions)
│   ├── __init__.py
│   ├── system_monitor.py       # តាមដានធនធានម៉ាស៊ីន (psutil, GPUtil)
│   ├── ffmpeg_helper.py        # ស្វែងរក និងដំណើរការ FFmpeg
│   └── logger.py               # ប្រព័ន្ធកត់ត្រា Log របស់កម្មវិធី
│
└── workspace/                  # ថតផ្ទុកឯកសារធ្វើការ
    ├── temp/                   # ថតឯកសារបណ្ដោះអាសន្ន (Intermediate audio/stems)
    └── output/                 # ថតលទ្ធផលវីដេអូចុងក្រោយ (Finished Dubbed Videos)
```

---

## 🛠️ បណ្ណាល័យសំខាន់ៗដែលបានកំណត់ (Dependencies)

1. **UI Framework**: `PyQt6`, `qtawesome` (Icons ស្អាតៗ)
2. **បំបែកសំឡេង & កាត់តវីដេអូ**: `ffmpeg-python`, `demucs`, `torch`, `torchaudio`, `pydub`
3. **បម្លែងសំឡេងទៅជាអក្សរ (Speech-to-Text)**: `faster-whisper`, `openai-whisper`
4. **បកប្រែភាសា (Translation)**: `google-generativeai` (Gemini API), `deep-translator`
5. **បង្កើតសំឡេងនិយាយខ្មែរ (Text-to-Speech)**: `edge-tts` (សំឡេង `km-KH-PisethNeural` និង `km-KH-SreymomNeural`)
6. **តាមដានស្ថានភាពម៉ាស៊ីន (System Monitor)**: `psutil`, `GPUtil` (បង្ហាញ CPU, GPU, RAM នៅរបារខាងក្រោម)
7. **បរិស្ថាន & ជំនួយបន្ថែម**: `python-dotenv`, `tqdm`

---

## 🚀 របៀបដំឡើង និងដំណើរការ (Installation & Setup)

### ជំហានទី ១៖ បង្កើត Virtual Environment (ផ្ដល់អនុសាសន៍)
```bash
python -m venv venv
# បើកដំណើរការ venv នៅលើ Windows:
.\venv\Scripts\activate
```

### ជំហានទី ២៖ ដំឡើងបណ្ណាល័យ
```bash
pip install -r requirements.txt
```

### ជំហានទី ៣៖ កំណត់ API Key
ចម្លងឯកសារ `.env.example` ទៅជា `.env` រួចបំពេញ `GEMINI_API_KEY` របស់អ្នក៖
```bash
copy .env.example .env
```

### ជំហានទី ៤៖ ដំណើរការកម្មវិធី
```bash
python main.py
```
