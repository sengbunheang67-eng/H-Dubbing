"""
Speaker review: before the Khmer voices are generated, the user checks each character found by the
voice-prints, listens to a sample and sets male/female once for all of that character's lines.
"""
from PyQt6.QtCore import Qt, QTimer, QUrl
from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer
from PyQt6.QtWidgets import (
    QButtonGroup, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QRadioButton, QScrollArea,
    QVBoxLayout, QWidget
)
import qtawesome as qta

from config.settings import get_app_icon


class SpeakerReviewDialog(QDialog):
    """Modal-less dialog for one episode. Result: self.result_map = {"A": "male", ...}."""

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.result_map = {}
        self.names = {}
        self._name_edits = {}
        self._groups = {}
        self._play_btns = {}
        self._playing = None
        self.setWindowTitle(f"👥 ពិនិត្យតួអង្គ — {ctx.file_name}")
        icon = get_app_icon()
        if icon:
            self.setWindowIcon(icon)
        self.setMinimumSize(620, 460)
        self.setStyleSheet(
            "QDialog { background-color: #140c10; color: #fbf4f5; }"
            "QLabel { color: #fbf4f5; background: transparent; }"
            "QFrame#SpkRow { background-color: #1c1116; border: 1px solid #2c1a21; border-radius: 10px; }"
            "QFrame#SpkRow[unsure=\"true\"] { border: 1px solid #b45309; }"
            "QRadioButton { color: #fbf4f5; font-size: 13px; padding: 4px 8px; }"
            "QScrollArea { border: none; background: transparent; }"
            "QLineEdit { background-color: #140c10; color: #fbf4f5; border: 1px solid #3a2530;"
            " border-radius: 6px; padding: 3px 6px; font-size: 12px; }"
        )

        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.player.playbackStateChanged.connect(self._on_play_state)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)
        head = QLabel(
            f"<b style='font-size:16px'>{ctx.file_name}</b><br>"
            "<span style='color:#a8868c'>ចុច ▶ ស្ដាប់សំឡេងតួនីមួយៗ ហើយជ្រើស ប្រុស ឬ ស្រី — "
            "ឃ្លាទាំងអស់របស់តួនោះនឹងប្រើសំឡេងដូចគ្នា</span>")
        head.setWordWrap(True)
        lay.addWidget(head)

        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(8)
        segs = ctx.translated_segments or ctx.segments
        for row in ctx.speaker_table:
            bl.addWidget(self._make_row(row, segs))
        bl.addStretch()
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(body)
        lay.addWidget(sc, stretch=1)

        ungrouped = sum(1 for s in segs if not s.get("speaker"))
        if ungrouped:
            note = QLabel(f"ℹ️ {ungrouped} ឃ្លាខ្លីពេក/និយាយតែម្ដង មិនបានចូលក្រុម — ប្រើការសម្រេចម្ដងមួយឃ្លា")
            note.setObjectName("MutedText")
            note.setWordWrap(True)
            lay.addWidget(note)

        btns = QHBoxLayout()
        self.btn_ok = QPushButton("  យល់ព្រម — បង្កើតសំឡេង")
        self.btn_ok.setObjectName("PrimaryBtn")
        self.btn_ok.setIcon(qta.icon("fa5s.check", color="#ffffff"))
        btns.addStretch()
        btns.addWidget(self.btn_ok)
        lay.addLayout(btns)
        self.btn_ok.clicked.connect(self.accept)

        # The batch may be cancelled while this dialog is open
        self._watch = QTimer(self)
        self._watch.timeout.connect(self._check_cancelled)
        self._watch.start(400)

    def _make_row(self, row: dict, segs: list) -> QFrame:
        spk = row["speaker"]
        fr = QFrame()
        fr.setObjectName("SpkRow")
        fr.setProperty("unsure", "false" if row["sure"] else "true")
        h = QHBoxLayout(fr)
        h.setContentsMargins(12, 10, 12, 10)
        h.setSpacing(10)

        play = QPushButton()
        play.setFixedSize(40, 40)
        play.setIcon(qta.icon("fa5s.play", color="#ffffff"))
        play.setToolTip("ស្ដាប់សំឡេងតួនេះ")
        sample = (self.ctx.speaker_samples or {}).get(spk)
        play.setEnabled(bool(sample))
        play.clicked.connect(lambda _=False, s=spk: self._toggle_play(s))
        self._play_btns[spk] = play
        h.addWidget(play)

        examples = [segs[i] for i in sorted(row["lines"], key=lambda i: -(
            float(segs[i].get("end", 0)) - float(segs[i].get("start", 0))))[:2]]
        ex_txt = "<br>".join(f"“{(e.get('text') or '')[:60]}”" for e in examples)
        known = row.get("known") or {}
        if known:
            eps = len(known.get("episodes") or [])
            status = (f" <span style='color:#4ade80'>🧠 ស្គាល់ពីភាគមុន ({eps} ភាគ"
                      f"{', បានពិនិត្យ' if known.get('confirmed') else ''})</span>")
        else:
            status = "" if row["sure"] else " <span style='color:#fbbf24'>⚠️ មិនច្បាស់ សូមស្ដាប់</span>"
        pitch = f" • ~{int(row['pitch_hz'])} Hz" if row.get("pitch_hz") else ""
        info = QLabel(f"<b style='font-size:14px'>តួ {spk}</b>"
                      f" <span style='color:#a8868c'>{len(row['lines'])} ឃ្លា • {row['seconds']:.0f} វិនាទី{pitch}</span>"
                      f"{status}<br><span style='color:#cbb5ba; font-size:12px'>{ex_txt}</span>")
        info.setWordWrap(True)
        name = QLineEdit(known.get("name", ""))
        name.setPlaceholderText("ឈ្មោះតួ (មិនចាំបាច់) ឧ. នាងទី៦")
        name.setMaxLength(40)
        self._name_edits[spk] = name
        col = QVBoxLayout()
        col.setSpacing(4)
        col.addWidget(info)
        col.addWidget(name)
        h.addLayout(col, stretch=1)

        grp = QButtonGroup(fr)
        rb_m = QRadioButton("👨 ប្រុស")
        rb_f = QRadioButton("👩 ស្រី")
        grp.addButton(rb_m)
        grp.addButton(rb_f)
        (rb_m if row["gender"] == "male" else rb_f).setChecked(True)
        self._groups[spk] = (rb_m, rb_f)
        v = QVBoxLayout()
        v.addWidget(rb_m)
        v.addWidget(rb_f)
        h.addLayout(v)
        return fr

    # ---- audio -------------------------------------------------------------------------------
    def _toggle_play(self, spk: str):
        if self._playing == spk and self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.stop()
            return
        path = (self.ctx.speaker_samples or {}).get(spk)
        if not path:
            return
        self.player.stop()
        self._playing = spk
        self.player.setSource(QUrl.fromLocalFile(path))
        self.player.play()

    def _on_play_state(self, state):
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        for spk, b in self._play_btns.items():
            on = playing and spk == self._playing
            b.setIcon(qta.icon("fa5s.stop" if on else "fa5s.play", color="#ffffff"))

    # ---- result ------------------------------------------------------------------------------
    def _collect(self):
        self.result_map = {spk: ("male" if rb_m.isChecked() else "female")
                           for spk, (rb_m, rb_f) in self._groups.items()}
        self.names = {spk: e.text().strip() for spk, e in self._name_edits.items()}

    def _check_cancelled(self):
        if getattr(self.ctx, "is_cancelled", False):
            self.reject()

    def done(self, r):
        self._watch.stop()
        self.player.stop()
        self.player.setSource(QUrl())  # release the sample file so the temp folder can be deleted
        if r == QDialog.DialogCode.Accepted:
            self._collect()
        # Closing with X = keep the automatic decision (result_map stays empty)
        super().done(r)
