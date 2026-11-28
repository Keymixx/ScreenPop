import sys

# Contournement Python 3.15 (PEP 810) + PySide6/shiboken6 :
# le hook d'import de shiboken6 casse les lazy imports de la stdlib (ex: asyncio -> ThreadPoolExecutor)
if hasattr(sys, "set_lazy_imports_filter"):
    sys.set_lazy_imports_filter(lambda *args: False)

import asyncio
from concurrent.futures.thread import ThreadPoolExecutor
import datetime
import json
import shutil
import subprocess
import tempfile
import threading
import urllib.request
import uuid
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from bot import (
    ENV_FILE,
    PROJECT_DIR,
    BotConfig,
    MediaType,
    PcDisplayPayload,
    ShieldMediaBot,
    load_config_from_env,
    save_ui_settings_to_env,
)

OVERLAY_SCRIPT = PROJECT_DIR / "pc_overlay.py"

DEFAULT_TEST_IMAGE = "https://picsum.photos/640/360"
DEFAULT_TEST_VIDEO = "https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4"

CORNER_OPTIONS = [
    ("bottom_end", "En bas à droite"),
    ("bottom_start", "En bas à gauche"),
    ("top_end", "En haut à droite"),
    ("top_start", "En haut à gauche"),
]

DARK_STYLESHEET = """
QMainWindow, QWidget#Root {
    background-color: #1e1f22;
    color: #f2f3f5;
    font-family: "Cantarell", "Inter", "Segoe UI", sans-serif;
    font-size: 13px;
}
QFrame.Card {
    background-color: #2b2d31;
    border: 1px solid #383a40;
    border-radius: 12px;
}
QLabel.SectionTitle {
    color: #b5bac1;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.6px;
}
QLabel.CardTitle {
    color: #f2f3f5;
    font-size: 14px;
    font-weight: 600;
}
QLabel.Hint {
    color: #949ba4;
    font-size: 12px;
}
QLineEdit, QSpinBox, QComboBox {
    background-color: #1e1f22;
    color: #f2f3f5;
    border: 1px solid #3f4147;
    border-radius: 6px;
    padding: 6px 8px;
}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus {
    border: 1px solid #5865f2;
}
QPushButton {
    background-color: #383a40;
    color: #f2f3f5;
    border: none;
    border-radius: 8px;
    padding: 8px 14px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #464950;
}
QPushButton:pressed {
    background-color: #2f3136;
}
QPushButton:disabled {
    background-color: #2b2d31;
    color: #6d6f78;
}
QPushButton#PowerButton[running="false"] {
    background-color: #23a55a;
    color: #ffffff;
    font-size: 14px;
    padding: 10px 20px;
}
QPushButton#PowerButton[running="false"]:hover {
    background-color: #1f9350;
}
QPushButton#PowerButton[running="true"] {
    background-color: #da373c;
    color: #ffffff;
    font-size: 14px;
    padding: 10px 20px;
}
QPushButton#PowerButton[running="true"]:hover {
    background-color: #c12f34;
}
QPlainTextEdit {
    background-color: #18191c;
    color: #dbdee1;
    border: 1px solid #32343a;
    border-radius: 8px;
    padding: 8px;
    font-family: "JetBrains Mono", "Fira Code", monospace;
    font-size: 12px;
}
QCheckBox {
    color: #dbdee1;
    spacing: 8px;
}
"""


class ToggleSwitch(QtWidgets.QCheckBox):
    """Interrupteur ON/OFF moderne."""

    def __init__(self, checked: bool = False, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setChecked(checked)
        self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(48, 26)

    def hitButton(self, pos: QtCore.QPoint) -> bool:
        return self.rect().contains(pos)

    def paintEvent(self, event: QtGui.QPaintEvent) -> None:
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)

        rect = self.rect()
        bg_color = QtGui.QColor("#23a55a" if self.isChecked() else "#4e5058")
        if not self.isEnabled():
            bg_color = QtGui.QColor("#383a40")

        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(bg_color)
        painter.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)

        margin = 3
        knob_d = rect.height() - margin * 2
        knob_x = rect.width() - knob_d - margin if self.isChecked() else margin
        painter.setBrush(QtGui.QColor("#ffffff"))
        painter.drawEllipse(knob_x, margin, knob_d, knob_d)
        painter.end()


class BotSignals(QtCore.QObject):
    log_signal = QtCore.Signal(str)
    status_signal = QtCore.Signal(str, str)
    pc_display_signal = QtCore.Signal(object, bool)
    calibration_signal = QtCore.Signal(dict)


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("ScreenPop — Overlay Discord (PC & Android TV)")
        self.resize(680, 660)
        self.setMinimumSize(600, 560)

        self.config: BotConfig = load_config_from_env()
        self.signals = BotSignals()
        self.signals.log_signal.connect(self._append_log)
        self.signals.status_signal.connect(self._update_status)
        self.signals.pc_display_signal.connect(self._handle_pc_display)
        self.signals.calibration_signal.connect(self._apply_calibration)

        self._overlay_proc: subprocess.Popen[bytes] | None = None
        self._calib_proc: subprocess.Popen[str] | None = None
        self._bot: ShieldMediaBot | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._running = False
        self._test_temp_dir = Path(tempfile.mkdtemp(prefix="shield-bot-test-"))

        self._build_ui()
        self._sync_ui_from_config()
        self._update_status("stopped", "Arrêté")
        self._append_log("Prêt. Clique sur « Allumer le bot » pour démarrer.")

    def _build_ui(self) -> None:
        root = QtWidgets.QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)

        main_layout = QtWidgets.QVBoxLayout(root)
        main_layout.setContentsMargins(18, 18, 18, 18)
        main_layout.setSpacing(14)

        # --- Carte d'alimentation (Allumer / Fermer) ---
        power_card = QtWidgets.QFrame()
        power_card.setProperty("class", "Card")
        power_layout = QtWidgets.QHBoxLayout(power_card)
        power_layout.setContentsMargins(16, 14, 16, 14)

        title_col = QtWidgets.QVBoxLayout()
        title_col.setSpacing(4)
        app_title = QtWidgets.QLabel("ScreenPop")
        app_title.setStyleSheet("font-size: 18px; font-weight: 700; color: #ffffff;")
        self.status_label = QtWidgets.QLabel("● Arrêté")
        self.status_label.setStyleSheet("font-size: 13px; font-weight: 600; color: #949ba4;")
        title_col.addWidget(app_title)
        title_col.addWidget(self.status_label)

        self.power_btn = QtWidgets.QPushButton("▶  Allumer le bot")
        self.power_btn.setObjectName("PowerButton")
        self.power_btn.setProperty("running", "false")
        self.power_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.power_btn.clicked.connect(self._toggle_bot)

        power_layout.addLayout(title_col, stretch=1)
        power_layout.addWidget(self.power_btn)
        main_layout.addWidget(power_card)

        # --- Cibles indépendantes (NVIDIA Shield & PC) ---
        targets_header = QtWidgets.QLabel("CIBLES D'AFFICHAGE (ACTIVABLES INDÉPENDAMMENT)")
        targets_header.setProperty("class", "SectionTitle")
        main_layout.addWidget(targets_header)

        targets_row = QtWidgets.QHBoxLayout()
        targets_row.setSpacing(12)

        # Carte Shield
        shield_card = QtWidgets.QFrame()
        shield_card.setProperty("class", "Card")
        shield_layout = QtWidgets.QVBoxLayout(shield_card)
        shield_layout.setContentsMargins(14, 12, 14, 12)
        shield_layout.setSpacing(8)

        shield_top = QtWidgets.QHBoxLayout()
        shield_title = QtWidgets.QLabel("📺  Android TV / Shield")
        shield_title.setProperty("class", "CardTitle")
        self.shield_toggle = ToggleSwitch(self.config.enable_shield)
        self.shield_toggle.toggled.connect(self._on_settings_changed)
        shield_top.addWidget(shield_title)
        shield_top.addStretch()
        shield_top.addWidget(self.shield_toggle)

        shield_ip_row = QtWidgets.QHBoxLayout()
        ip_lbl = QtWidgets.QLabel("IP :")
        ip_lbl.setProperty("class", "Hint")
        self.shield_ip_edit = QtWidgets.QLineEdit()
        self.shield_ip_edit.setPlaceholderText("192.168.1.50")
        self.shield_ip_edit.editingFinished.connect(self._on_settings_changed)
        shield_ip_row.addWidget(ip_lbl)
        shield_ip_row.addWidget(self.shield_ip_edit)

        shield_hint = QtWidgets.QLabel("Overlay TvOverlay (port 5001)")
        shield_hint.setProperty("class", "Hint")

        shield_layout.addLayout(shield_top)
        shield_layout.addLayout(shield_ip_row)
        shield_layout.addWidget(shield_hint)

        # Carte PC
        pc_card = QtWidgets.QFrame()
        pc_card.setProperty("class", "Card")
        pc_layout = QtWidgets.QVBoxLayout(pc_card)
        pc_layout.setContentsMargins(14, 12, 14, 12)
        pc_layout.setSpacing(8)

        pc_top = QtWidgets.QHBoxLayout()
        pc_title = QtWidgets.QLabel("🖥️  Cet ordinateur (PC)")
        pc_title.setProperty("class", "CardTitle")
        self.pc_toggle = ToggleSwitch(self.config.enable_pc)
        self.pc_toggle.toggled.connect(self._on_settings_changed)
        pc_top.addWidget(pc_title)
        pc_top.addStretch()
        pc_top.addWidget(self.pc_toggle)

        self.pc_sound_check = QtWidgets.QCheckBox("🔊 Son sur les vidéos PC")
        self.pc_sound_check.toggled.connect(self._on_settings_changed)

        size_row = QtWidgets.QHBoxLayout()
        size_row.setSpacing(6)
        lbl_w = QtWidgets.QLabel("L :")
        lbl_w.setProperty("class", "Hint")
        self.pc_w_spin = QtWidgets.QSpinBox()
        self.pc_w_spin.setRange(220, 1400)
        self.pc_w_spin.setSingleStep(20)
        self.pc_w_spin.setSuffix(" px")
        self.pc_w_spin.valueChanged.connect(self._on_settings_changed)

        lbl_h = QtWidgets.QLabel("H :")
        lbl_h.setProperty("class", "Hint")
        self.pc_h_spin = QtWidgets.QSpinBox()
        self.pc_h_spin.setRange(160, 1000)
        self.pc_h_spin.setSingleStep(20)
        self.pc_h_spin.setSuffix(" px")
        self.pc_h_spin.valueChanged.connect(self._on_settings_changed)

        size_row.addWidget(lbl_w)
        size_row.addWidget(self.pc_w_spin, stretch=1)
        size_row.addWidget(lbl_h)
        size_row.addWidget(self.pc_h_spin, stretch=1)

        calib_row = QtWidgets.QHBoxLayout()
        calib_row.setSpacing(6)
        self.calibrate_btn = QtWidgets.QPushButton("📐 Calibrer taille & position")
        self.calibrate_btn.setStyleSheet(
            "background-color: #5865f2; color: #ffffff; padding: 6px 10px;"
        )
        self.calibrate_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.calibrate_btn.clicked.connect(self._start_calibration)

        self.reset_pos_btn = QtWidgets.QPushButton("↺")
        self.reset_pos_btn.setToolTip("Revenir à la position automatique (coin)")
        self.reset_pos_btn.setFixedWidth(34)
        self.reset_pos_btn.setStyleSheet("padding: 6px 0px;")
        self.reset_pos_btn.clicked.connect(self._reset_pc_position)

        calib_row.addWidget(self.calibrate_btn, stretch=1)
        calib_row.addWidget(self.reset_pos_btn)

        self.pc_calib_label = QtWidgets.QLabel("")
        self.pc_calib_label.setProperty("class", "Hint")

        pc_layout.addLayout(pc_top)
        pc_layout.addWidget(self.pc_sound_check)
        pc_layout.addLayout(size_row)
        pc_layout.addLayout(calib_row)
        pc_layout.addWidget(self.pc_calib_label)

        targets_row.addWidget(shield_card, stretch=1)
        targets_row.addWidget(pc_card, stretch=1)
        main_layout.addLayout(targets_row)

        # --- Réglages rapides & Actions ---
        settings_card = QtWidgets.QFrame()
        settings_card.setProperty("class", "Card")
        settings_layout = QtWidgets.QVBoxLayout(settings_card)
        settings_layout.setContentsMargins(14, 12, 14, 12)
        settings_layout.setSpacing(10)

        row1 = QtWidgets.QHBoxLayout()
        row1.setSpacing(10)

        lbl_photo = QtWidgets.QLabel("Photo (s) :")
        self.photo_sec_spin = QtWidgets.QSpinBox()
        self.photo_sec_spin.setRange(1, 60)
        self.photo_sec_spin.valueChanged.connect(self._on_settings_changed)

        lbl_video = QtWidgets.QLabel("Vidéo / GIF (s) :")
        self.video_sec_spin = QtWidgets.QSpinBox()
        self.video_sec_spin.setRange(1, 120)
        self.video_sec_spin.valueChanged.connect(self._on_settings_changed)

        lbl_corner = QtWidgets.QLabel("Coin :")
        self.corner_combo = QtWidgets.QComboBox()
        self.corner_combo.setMinimumWidth(155)
        for value, label in CORNER_OPTIONS:
            self.corner_combo.addItem(label, value)
        self.corner_combo.currentIndexChanged.connect(self._on_settings_changed)

        row1.addWidget(lbl_photo)
        row1.addWidget(self.photo_sec_spin)
        row1.addSpacing(8)
        row1.addWidget(lbl_video)
        row1.addWidget(self.video_sec_spin)
        row1.addSpacing(8)
        row1.addWidget(lbl_corner)
        row1.addWidget(self.corner_combo, stretch=1)

        row2 = QtWidgets.QHBoxLayout()
        row2.setSpacing(8)
        self.test_img_btn = QtWidgets.QPushButton("🧪 Tester Photo")
        self.test_img_btn.clicked.connect(lambda: self._run_test("image"))
        self.test_vid_btn = QtWidgets.QPushButton("🎬 Tester Vidéo")
        self.test_vid_btn.clicked.connect(lambda: self._run_test("video"))
        self.open_env_btn = QtWidgets.QPushButton("⚙️ Ouvrir .env")
        self.open_env_btn.clicked.connect(self._open_env_file)

        row2.addWidget(self.test_img_btn)
        row2.addWidget(self.test_vid_btn)
        row2.addStretch()
        row2.addWidget(self.open_env_btn)

        settings_layout.addLayout(row1)
        settings_layout.addLayout(row2)
        main_layout.addWidget(settings_card)

        # --- Journal en direct ---
        log_header = QtWidgets.QHBoxLayout()
        log_title = QtWidgets.QLabel("JOURNAL EN DIRECT")
        log_title.setProperty("class", "SectionTitle")
        clear_btn = QtWidgets.QPushButton("Effacer")
        clear_btn.setStyleSheet("padding: 4px 10px; font-size: 11px;")
        clear_btn.clicked.connect(lambda: self.log_view.clear())
        log_header.addWidget(log_title)
        log_header.addStretch()
        log_header.addWidget(clear_btn)
        main_layout.addLayout(log_header)

        self.log_view = QtWidgets.QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(400)
        main_layout.addWidget(self.log_view, stretch=1)

    def _sync_ui_from_config(self) -> None:
        widgets = [
            self.shield_toggle,
            self.shield_ip_edit,
            self.pc_toggle,
            self.pc_sound_check,
            self.pc_w_spin,
            self.pc_h_spin,
            self.photo_sec_spin,
            self.video_sec_spin,
            self.corner_combo,
        ]
        for w in widgets:
            w.blockSignals(True)

        self.shield_toggle.setChecked(self.config.enable_shield)
        self.shield_ip_edit.setText(self.config.shield_ip)
        self.pc_toggle.setChecked(self.config.enable_pc)
        self.pc_sound_check.setChecked(self.config.pc_video_sound)
        self.pc_w_spin.setValue(self.config.pc_overlay_width)
        self.pc_h_spin.setValue(self.config.pc_overlay_height)
        self.photo_sec_spin.setValue(self.config.display_seconds)
        self.video_sec_spin.setValue(self.config.video_display_seconds)
        idx = self.corner_combo.findData(self.config.overlay_corner)
        self.corner_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self._refresh_calib_label()

        for w in widgets:
            w.blockSignals(False)

    def _refresh_calib_label(self) -> None:
        if self.config.pc_overlay_x is not None and self.config.pc_overlay_y is not None:
            pos_txt = f"Position : ({self.config.pc_overlay_x}, {self.config.pc_overlay_y})"
        else:
            pos_txt = "Position : Coin auto"
        self.pc_calib_label.setText(pos_txt)

    def _on_settings_changed(self) -> None:
        self.config.enable_shield = self.shield_toggle.isChecked()
        self.config.shield_ip = self.shield_ip_edit.text().strip()
        self.config.enable_pc = self.pc_toggle.isChecked()
        self.config.pc_video_sound = self.pc_sound_check.isChecked()
        self.config.pc_overlay_width = self.pc_w_spin.value()
        self.config.pc_overlay_height = self.pc_h_spin.value()
        self.config.display_seconds = self.photo_sec_spin.value()
        self.config.video_display_seconds = self.video_sec_spin.value()
        self.config.overlay_corner = str(self.corner_combo.currentData())
        self._refresh_calib_label()

        try:
            save_ui_settings_to_env(self.config)
        except OSError as exc:
            self._append_log(f"Impossible de sauvegarder .env : {exc}")

        if self._running:
            targets = []
            if self.config.enable_shield:
                targets.append("Shield")
            if self.config.enable_pc:
                targets.append("PC")
            self._append_log(
                f"Cibles mises à jour : {', '.join(targets) if targets else 'Aucune active'}"
            )

    def _append_log(self, text: str) -> None:
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        self.log_view.appendPlainText(f"[{ts}] {text}")

    def _update_status(self, state: str, detail: str) -> None:
        colors = {
            "stopped": "#949ba4",
            "starting": "#f0b232",
            "online": "#23a55a",
            "error": "#f23f43",
        }
        color = colors.get(state, "#949ba4")
        self.status_label.setText(f"● {detail}")
        self.status_label.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {color};")

        is_active = state in ("starting", "online")
        self._running = is_active
        self.power_btn.setProperty("running", "true" if is_active else "false")
        self.power_btn.setText("■  Fermer le bot" if is_active else "▶  Allumer le bot")
        self.power_btn.style().unpolish(self.power_btn)
        self.power_btn.style().polish(self.power_btn)

    def _stop_overlay_process(self) -> None:
        if self._overlay_proc and self._overlay_proc.poll() is None:
            try:
                self._overlay_proc.terminate()
            except OSError:
                pass
        self._overlay_proc = None

    def _stop_calib_process(self) -> None:
        if self._calib_proc and self._calib_proc.poll() is None:
            try:
                self._calib_proc.terminate()
            except OSError:
                pass
        self._calib_proc = None

    def _start_calibration(self) -> None:
        if self._calib_proc and self._calib_proc.poll() is None:
            self._append_log("Une fenêtre de calibration est déjà ouverte.")
            return
        self._stop_overlay_process()
        result_file = self._test_temp_dir / f"calib-{uuid.uuid4().hex}.json"
        cmd = [
            sys.executable,
            str(OVERLAY_SCRIPT),
            "--calibrate",
            "--width",
            str(self.config.pc_overlay_width),
            "--height",
            str(self.config.pc_overlay_height),
            "--corner",
            self.config.overlay_corner,
            "--result-file",
            str(result_file),
        ]
        if self.config.pc_overlay_x is not None and self.config.pc_overlay_y is not None:
            cmd.extend(["--x", str(self.config.pc_overlay_x), "--y", str(self.config.pc_overlay_y)])

        self._append_log("Calibration ouverte : déplace et redimensionne le cadre puis clique sur « Enregistrer ».")
        threading.Thread(
            target=self._run_calibration_worker, args=(cmd, result_file), daemon=True
        ).start()

    def _subprocess_kwargs(self) -> dict[str, object]:
        if sys.platform == "win32":
            return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
        return {}

    def _run_calibration_worker(self, cmd: list[str], result_file: Path) -> None:
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                **self._subprocess_kwargs(),
            )
            self._calib_proc = proc
            stdout, _ = proc.communicate()
            self._calib_proc = None
            if proc.returncode == 0:
                raw = ""
                if result_file.exists():
                    raw = result_file.read_text(encoding="utf-8").strip()
                elif stdout.strip():
                    raw = stdout.strip().splitlines()[-1]
                if raw:
                    self.signals.calibration_signal.emit(json.loads(raw))
        except Exception as exc:
            self.signals.log_signal.emit(f"Erreur calibration : {exc}")
        finally:
            try:
                result_file.unlink(missing_ok=True)
            except OSError:
                pass

    def _apply_calibration(self, data: dict) -> None:
        action = data.get("action")
        if "width" in data:
            self.config.pc_overlay_width = int(data["width"])
        if "height" in data:
            self.config.pc_overlay_height = int(data["height"])

        if action == "save":
            self.config.pc_overlay_x = int(data["x"])
            self.config.pc_overlay_y = int(data["y"])
            self._append_log(
                f"Calibration enregistrée : {self.config.pc_overlay_width}×{self.config.pc_overlay_height} px "
                f"à ({self.config.pc_overlay_x}, {self.config.pc_overlay_y})."
            )
        elif action == "reset_pos":
            self.config.pc_overlay_x = None
            self.config.pc_overlay_y = None
            self._append_log(
                f"Taille enregistrée ({self.config.pc_overlay_width}×{self.config.pc_overlay_height} px) "
                "avec position automatique (coin)."
            )

        self._sync_ui_from_config()
        try:
            save_ui_settings_to_env(self.config)
        except OSError as exc:
            self._append_log(f"Impossible de sauvegarder .env : {exc}")

    def _reset_pc_position(self) -> None:
        self.config.pc_overlay_x = None
        self.config.pc_overlay_y = None
        self.config.pc_overlay_width = 380
        self.config.pc_overlay_height = 300
        self._sync_ui_from_config()
        try:
            save_ui_settings_to_env(self.config)
        except OSError as exc:
            self._append_log(f"Impossible de sauvegarder .env : {exc}")
        self._append_log("Taille et position PC réinitialisées par défaut (380×300 px, coin auto).")

    def _handle_pc_display(self, payload: PcDisplayPayload, cleanup_file: bool) -> None:
        self._stop_overlay_process()
        try:
            # Copie dédiée pour le processus overlay afin qu'il gère lui-même sa suppression
            suffix = payload.file_path.suffix or ".bin"
            overlay_file = self._test_temp_dir / f"overlay-{uuid.uuid4().hex}{suffix}"
            shutil.copy2(payload.file_path, overlay_file)
            if cleanup_file:
                payload.file_path.unlink(missing_ok=True)

            cmd = [
                sys.executable,
                str(OVERLAY_SCRIPT),
                "--type",
                payload.media_type,
                "--file",
                str(overlay_file),
                "--author",
                payload.author,
                "--caption",
                payload.caption,
                "--duration",
                str(payload.duration),
                "--corner",
                payload.corner,
                "--width",
                str(payload.width),
                "--height",
                str(payload.height),
                "--delete-file",
            ]
            if payload.pos_x is not None and payload.pos_y is not None:
                cmd.extend(["--x", str(payload.pos_x), "--y", str(payload.pos_y)])
            if payload.play_sound:
                cmd.append("--sound")

            self._overlay_proc = subprocess.Popen(cmd, **self._subprocess_kwargs())
        except Exception as exc:
            self._append_log(f"Impossible d'ouvrir l'overlay PC : {exc}")

    def _open_env_file(self) -> None:
        if not ENV_FILE.exists():
            example = PROJECT_DIR / ".env.example"
            if example.exists():
                shutil.copy2(example, ENV_FILE)
            else:
                save_ui_settings_to_env(self.config)
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(ENV_FILE)))
        self._append_log("Ouverture de .env. Redémarre le bot après avoir modifié le token ou le salon.")

    def _toggle_bot(self) -> None:
        if self._running:
            self._stop_bot()
        else:
            self._start_bot()

    def _start_bot(self) -> None:
        # Recharge le token et l'ID du salon depuis .env au cas où l'utilisateur vient de les modifier
        fresh = load_config_from_env()
        self.config.discord_token = fresh.discord_token
        self.config.discord_channel_id = fresh.discord_channel_id
        self.config.shield_port = fresh.shield_port
        self.config.image_mode = fresh.image_mode
        self.config.show_author = fresh.show_author
        self.config.local_media_host = fresh.local_media_host
        self.config.local_media_port = fresh.local_media_port

        if not self.config.discord_token or self.config.discord_token == "ton_token_discord_ici":
            self._update_status("error", "Token Discord manquant")
            self._append_log("Erreur : renseigne DISCORD_TOKEN dans .env (bouton « Ouvrir .env »).")
            return
        if not self.config.discord_channel_id or self.config.discord_channel_id == 123456789012345678:
            self._update_status("error", "ID de salon manquant")
            self._append_log("Erreur : renseigne DISCORD_CHANNEL_ID dans .env (bouton « Ouvrir .env »).")
            return

        self._update_status("starting", "Connexion à Discord...")
        self._append_log("Démarrage du bot Discord...")

        self._thread = threading.Thread(target=self._run_bot_thread, daemon=True)
        self._thread.start()

    def _run_bot_thread(self) -> None:
        loop = asyncio.new_event_loop()
        loop.set_default_executor(ThreadPoolExecutor(thread_name_prefix="asyncio"))
        asyncio.set_event_loop(loop)
        self._loop = loop

        bot = ShieldMediaBot(
            config=self.config,
            on_log=lambda msg: self.signals.log_signal.emit(msg),
            on_status=lambda st, dt: self.signals.status_signal.emit(st, dt),
            on_pc_display=lambda payload: self.signals.pc_display_signal.emit(payload, False),
        )
        self._bot = bot

        async def runner() -> None:
            try:
                async with bot:
                    await bot.start(self.config.discord_token)
            except asyncio.CancelledError:
                pass
            except Exception as exc:
                self.signals.log_signal.emit(f"Erreur bot Discord : {exc}")
                self.signals.status_signal.emit("error", "Erreur de connexion")
            finally:
                if not bot.is_closed():
                    await bot.close()

        try:
            loop.run_until_complete(runner())
        finally:
            loop.close()
            self._bot = None
            self._loop = None

    def _stop_bot(self) -> None:
        self._append_log("Arrêt du bot demandé...")
        if self._bot and self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(self._bot.close(), self._loop)
        else:
            self._update_status("stopped", "Arrêté")

    def _run_test(self, media_type: MediaType) -> None:
        url = DEFAULT_TEST_VIDEO if media_type == "video" else DEFAULT_TEST_IMAGE
        if not self.config.enable_shield and not self.config.enable_pc:
            self._append_log("Active au moins une cible (Shield ou PC) pour tester !")
            return

        if self._bot and self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(
                self._bot.enqueue_manual_test(media_type, url), self._loop
            )
            return

        # Permet de tester même quand le bot Discord est arrêté
        threading.Thread(
            target=self._standalone_test_worker, args=(media_type, url), daemon=True
        ).start()

    def _standalone_test_worker(self, media_type: MediaType, url: str) -> None:
        import json

        duration = (
            self.config.video_display_seconds
            if media_type == "video"
            else self.config.display_seconds
        )
        self.signals.log_signal.emit(f"Lancement d'un test ({media_type}, {duration}s)...")

        if self.config.enable_pc:
            try:
                ext = ".mp4" if media_type == "video" else ".jpg"
                dest = self._test_temp_dir / f"test-{uuid.uuid4().hex}{ext}"
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=15) as resp:
                    dest.write_bytes(resp.read())
                self.signals.pc_display_signal.emit(
                    PcDisplayPayload(
                        media_type=media_type,
                        file_path=dest,
                        author="Test PC",
                        caption=f"Affichage {media_type} ({duration}s)",
                        duration=duration,
                        corner=self.config.overlay_corner,
                        play_sound=self.config.pc_video_sound,
                        width=self.config.pc_overlay_width,
                        height=self.config.pc_overlay_height,
                        pos_x=self.config.pc_overlay_x,
                        pos_y=self.config.pc_overlay_y,
                    ),
                    True,
                )
                self.signals.log_signal.emit("Test affiché sur le PC.")
            except Exception as exc:
                self.signals.log_signal.emit(f"Erreur test PC : {exc}")

        if self.config.enable_shield:
            if not self.config.shield_ip:
                self.signals.log_signal.emit("Erreur test Shield : renseigne d'abord l'IP Shield.")
                return
            try:
                payload = {
                    "title": "Test Discord Bot",
                    "message": f"Affichage {media_type} ({duration}s)",
                    "appTitle": "Discord",
                    "seconds": duration,
                    "corner": self.config.overlay_corner,
                    "video" if media_type == "video" else "image": url,
                }
                data = json.dumps(payload).encode("utf-8")
                req = urllib.request.Request(
                    self.config.tvoverlay_url,
                    data=data,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=10) as resp:
                    if resp.status >= 400:
                        raise RuntimeError(f"HTTP {resp.status}")
                self.signals.log_signal.emit(f"Test envoyé sur la Shield ({self.config.shield_ip}).")
            except Exception as exc:
                self.signals.log_signal.emit(f"Erreur test Shield : {exc}")

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        self._stop_overlay_process()
        self._stop_calib_process()
        if self._bot and self._loop and self._loop.is_running():
            fut = asyncio.run_coroutine_threadsafe(self._bot.close(), self._loop)
            try:
                fut.result(timeout=3)
            except Exception:
                pass
        shutil.rmtree(self._test_temp_dir, ignore_errors=True)
        super().closeEvent(event)


def main() -> None:
    app = QtWidgets.QApplication([])
    app.setApplicationName("ScreenPop")
    app.setStyleSheet(DARK_STYLESHEET)

    window = MainWindow()
    window.show()
    app.exec()


if __name__ == "__main__":
    main()
