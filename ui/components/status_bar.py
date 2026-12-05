"""
Bottom Status Bar displaying CPU, GPU, RAM using QTimer (2 seconds interval).
"""
from PyQt6.QtWidgets import QStatusBar, QLabel, QWidget, QHBoxLayout, QFrame
from PyQt6.QtCore import QTimer
import qtawesome as qta
from utils.system_monitor import SystemMonitor

class SystemStatusBar(QStatusBar):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.monitor = SystemMonitor()
        self.init_ui()

        # Update stats every 2 seconds
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_stats)
        self.timer.start(2000)
        self.update_stats()

    def init_ui(self):
        container = QWidget()
        layout = QHBoxLayout(container)
        layout.setContentsMargins(16, 0, 16, 0)
        layout.setSpacing(18)

        # System Status Indicator
        self.status_icon = QLabel()
        self.status_icon.setPixmap(qta.icon("fa5s.circle", color="#10b981").pixmap(10, 10))
        self.status_text = QLabel("ប្រព័ន្ធរួចរាល់ (Ready)")
        self.status_text.setStyleSheet("color: #10b981; font-weight: 600; font-size: 12px;")

        # Divider 1
        d1 = QLabel("|")
        d1.setStyleSheet("color: #2b3145;")

        # CPU Monitor
        self.cpu_icon = QLabel()
        self.cpu_icon.setPixmap(qta.icon("fa5s.microchip", color="#4ade80").pixmap(14, 14))
        self.cpu_text = QLabel("CPU: 0%")
        self.cpu_text.setStyleSheet("font-size: 12px; font-weight: 600; color: #cbd5e1;")

        # Divider 2
        d2 = QLabel("|")
        d2.setStyleSheet("color: #2b3145;")

        # RAM Monitor
        self.ram_icon = QLabel()
        self.ram_icon.setPixmap(qta.icon("fa5s.memory", color="#38bdf8").pixmap(14, 14))
        self.ram_text = QLabel("RAM: 0%")
        self.ram_text.setStyleSheet("font-size: 12px; font-weight: 600; color: #cbd5e1;")

        # Divider 3
        d3 = QLabel("|")
        d3.setStyleSheet("color: #2b3145;")

        # GPU Monitor
        self.gpu_icon = QLabel()
        self.gpu_icon.setPixmap(qta.icon("fa5s.tv", color="#c084fc").pixmap(14, 14))
        self.gpu_text = QLabel("GPU: N/A")
        self.gpu_text.setStyleSheet("font-size: 12px; font-weight: 600; color: #cbd5e1;")

        # Add to layout
        layout.addWidget(self.status_icon)
        layout.addWidget(self.status_text)
        layout.addWidget(d1)
        layout.addWidget(self.cpu_icon)
        layout.addWidget(self.cpu_text)
        layout.addWidget(d2)
        layout.addWidget(self.ram_icon)
        layout.addWidget(self.ram_text)
        layout.addWidget(d3)
        layout.addWidget(self.gpu_icon)
        layout.addWidget(self.gpu_text)

        self.addPermanentWidget(container)

    def update_stats(self):
        # 1. CPU Usage
        try:
            cpu_usage = self.monitor.get_cpu_usage()
            self.cpu_text.setText(f"CPU: {cpu_usage:.1f}%")
            if cpu_usage > 85:
                self.cpu_text.setStyleSheet("font-size: 12px; font-weight: 600; color: #ef4444;")
            else:
                self.cpu_text.setStyleSheet("font-size: 12px; font-weight: 600; color: #cbd5e1;")
        except Exception:
            pass

        # 2. RAM Usage
        try:
            ram = self.monitor.get_ram_usage()
            self.ram_text.setText(f"RAM: {ram['percent']}% ({ram['used_gb']}G / {ram['total_gb']}G)")
        except Exception:
            pass

        # 3. GPU Usage
        try:
            gpus = self.monitor.get_gpu_usage()
            if gpus:
                primary_gpu = gpus[0]
                self.gpu_text.setText(f"GPU: {primary_gpu['load']}% ({primary_gpu['name']})")
            else:
                self.gpu_text.setText("GPU: Integrated / Idle")
        except Exception:
            self.gpu_text.setText("GPU: N/A")
