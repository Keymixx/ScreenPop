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
import socket
import subprocess
import tempfile
import threading
import urllib.request
import uuid
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from bot import (
    PROJECT_DIR,
    BotConfig,
    MediaType,
    PcDisplayPayload,
    RelayClient,
    load_config_from_env,
    parse_invite_string,
    save_ui_settings_to_env,
)
from updater import UpdateInfo, apply_update, check_for_updates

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
QScrollArea {
    background: transparent;
    border: none;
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
    padding: 7px 14px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #464950;
}
QPushButton:pressed {
    background-color: #2f3136;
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
QSlider::groove:horizontal {
    height: 6px;
    background: #1e1f22;
    border-radius: 3px;
}
QSlider::sub-page:horizontal {
    background: #5865f2;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    background: #ffffff;
    width: 14px;
    height: 14px;
    margin: -4px 0;
    border-radius: 7px;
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


class AppSignals(QtCore.QObject):
    log_signal = QtCore.Signal(str)
    status_signal = QtCore.Signal(str, str)
    pc_display_signal = QtCore.Signal(object, bool)
    calibration_signal = QtCore.Signal(dict)
    presence_signal = QtCore.Signal(list)
    update_check_signal = QtCore.Signal(object, bool)
    update_done_signal = QtCore.Signal(bool, str)


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("ScreenPop")

        self.config: BotConfig = load_config_from_env()
        self.config.app_mode = "client"

        self.signals = AppSignals()
        self.signals.log_signal.connect(self._append_log)
        self.signals.status_signal.connect(self._update_status)
        self.signals.pc_display_signal.connect(self._handle_pc_display)
        self.signals.calibration_signal.connect(self._apply_calibration)
        self.signals.presence_signal.connect(self._update_presence_ui)
        self.signals.update_check_signal.connect(self._on_update_check_result)
        self.signals.update_done_signal.connect(self._on_update_finished)

        self._overlay_proc: subprocess.Popen[bytes] | None = None
        self._calib_proc: subprocess.Popen[str] | None = None
        self._client: RelayClient | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._running = False
        self._updating = False
        self._test_temp_dir = Path(tempfile.mkdtemp(prefix="screenpop-ui-"))

        self._build_ui()
        self._sync_ui_from_config()
        self._update_status("stopped", "Déconnecté")
        self._append_log("Prêt. Renseigne le serveur puis clique sur « Se connecter ».")

        # Empêche de rétrécir la fenêtre au point de couper les contrôles
        min_hint = self.centralWidget().minimumSizeHint()
        min_w = max(680, min_hint.width())
        min_h = max(650, min_hint.height())
        self.setMinimumSize(min_w, min_h)
        self.resize(max(720, min_w), max(690, min_h))

        # Vérifie silencieusement s'il existe une mise à jour sur GitHub après le démarrage
        QtCore.QTimer.singleShot(1500, lambda: self._check_updates(manual=False))

    def _build_ui(self) -> None:
        root = QtWidgets.QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)

        main_layout = QtWidgets.QVBoxLayout(root)
        main_layout.setContentsMargins(18, 16, 18, 16)
        main_layout.setSpacing(12)

        # --- En-tête + bouton Se connecter / Déconnecter ---
        power_card = QtWidgets.QFrame()
        power_card.setProperty("class", "Card")
        power_card.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed
        )
        power_layout = QtWidgets.QHBoxLayout(power_card)
        power_layout.setContentsMargins(16, 12, 16, 12)

        title_col = QtWidgets.QVBoxLayout()
        title_col.setSpacing(3)
        app_title = QtWidgets.QLabel("ScreenPop")
        app_title.setStyleSheet("font-size: 19px; font-weight: 700; color: #ffffff;")
        self.status_label = QtWidgets.QLabel("● Déconnecté")
        self.status_label.setStyleSheet("font-size: 13px; font-weight: 600; color: #949ba4;")
        title_col.addWidget(app_title)
        title_col.addWidget(self.status_label)

        self.check_update_btn = QtWidgets.QPushButton("🔄")
        self.check_update_btn.setToolTip("Vérifier les mises à jour sur GitHub")
        self.check_update_btn.setFixedSize(40, 40)
        self.check_update_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.check_update_btn.clicked.connect(lambda: self._check_updates(manual=True))

        self.power_btn = QtWidgets.QPushButton("▶  Se connecter")
        self.power_btn.setObjectName("PowerButton")
        self.power_btn.setProperty("running", "false")
        self.power_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.power_btn.clicked.connect(self._toggle_connection)

        power_layout.addLayout(title_col, stretch=1)
        power_layout.addWidget(self.check_update_btn)
        power_layout.addWidget(self.power_btn)
        main_layout.addWidget(power_card)

        # --- Bannière de mise à jour (cachée par défaut) ---
        self.update_banner = QtWidgets.QFrame()
        self.update_banner.setStyleSheet(
            "QFrame { background-color: rgba(88, 101, 242, 42); "
            "border: 1px solid rgba(88, 101, 242, 160); border-radius: 10px; }"
        )
        self.update_banner.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed
        )
        upd_layout = QtWidgets.QHBoxLayout(self.update_banner)
        upd_layout.setContentsMargins(12, 8, 12, 8)
        upd_layout.setSpacing(10)

        self.update_label = QtWidgets.QLabel("✨ Une mise à jour de ScreenPop est disponible !")
        self.update_label.setStyleSheet(
            "color: #ffffff; font-size: 12.5px; font-weight: 600; background: transparent; border: none;"
        )
        self.update_now_btn = QtWidgets.QPushButton("⬇ Mettre à jour & redémarrer")
        self.update_now_btn.setStyleSheet(
            "background-color: #5865f2; color: #ffffff; padding: 6px 12px;"
        )
        self.update_now_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.update_now_btn.clicked.connect(self._start_update)

        upd_layout.addWidget(self.update_label, stretch=1)
        upd_layout.addWidget(self.update_now_btn)
        self.update_banner.hide()
        main_layout.addWidget(self.update_banner)

        # --- Connexion au serveur (simple et clair) ---
        server_card = QtWidgets.QFrame()
        server_card.setProperty("class", "Card")
        server_card.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed
        )
        server_layout = QtWidgets.QGridLayout(server_card)
        server_layout.setContentsMargins(14, 12, 14, 12)
        server_layout.setHorizontalSpacing(10)
        server_layout.setVerticalSpacing(8)

        lbl_addr = QtWidgets.QLabel("Serveur :")
        lbl_addr.setProperty("class", "Hint")
        self.client_url_edit = QtWidgets.QLineEdit()
        self.client_url_edit.setPlaceholderText("https://ton-serveur.onrender.com  (ou lien screenpop://...)")
        self.client_url_edit.editingFinished.connect(self._on_client_url_edited)

        lbl_pw = QtWidgets.QLabel("Mot de passe :")
        lbl_pw.setProperty("class", "Hint")

        pw_row = QtWidgets.QHBoxLayout()
        pw_row.setSpacing(6)
        self.client_pw_edit = QtWidgets.QLineEdit()
        self.client_pw_edit.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        self.client_pw_edit.setPlaceholderText("Mot de passe du serveur")
        self.client_pw_edit.editingFinished.connect(self._on_settings_changed)

        self.toggle_pw_btn = QtWidgets.QPushButton("👁")
        self.toggle_pw_btn.setCheckable(True)
        self.toggle_pw_btn.setFixedWidth(36)
        self.toggle_pw_btn.setToolTip("Afficher / masquer le mot de passe")
        self.toggle_pw_btn.setStyleSheet("padding: 6px 0px;")
        self.toggle_pw_btn.toggled.connect(self._toggle_pw_visibility)

        pw_row.addWidget(self.client_pw_edit, stretch=1)
        pw_row.addWidget(self.toggle_pw_btn)

        lbl_name = QtWidgets.QLabel("Mon pseudo :")
        lbl_name.setProperty("class", "Hint")
        self.client_name_edit = QtWidgets.QLineEdit()
        self.client_name_edit.setPlaceholderText(socket.gethostname())
        self.client_name_edit.setFixedWidth(160)
        self.client_name_edit.editingFinished.connect(self._on_name_changed)

        pw_row.addSpacing(8)
        pw_row.addWidget(lbl_name)
        pw_row.addWidget(self.client_name_edit)

        server_layout.addWidget(lbl_addr, 0, 0)
        server_layout.addWidget(self.client_url_edit, 0, 1)
        server_layout.addWidget(lbl_pw, 1, 0)
        server_layout.addLayout(pw_row, 1, 1)
        server_layout.setColumnStretch(1, 1)
        main_layout.addWidget(server_card)

        # --- Qui a ScreenPop allumé en direct ---
        presence_card = QtWidgets.QFrame()
        presence_card.setProperty("class", "Card")
        presence_card.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed
        )
        presence_layout = QtWidgets.QHBoxLayout(presence_card)
        presence_layout.setContentsMargins(14, 9, 14, 9)
        presence_layout.setSpacing(8)

        self.presence_title = QtWidgets.QLabel("👥 En ligne (0) :")
        self.presence_title.setStyleSheet("color: #dbdee1; font-size: 12.5px; font-weight: 700;")

        self.presence_pills_layout = QtWidgets.QHBoxLayout()
        self.presence_pills_layout.setContentsMargins(0, 0, 0, 0)
        self.presence_pills_layout.setSpacing(6)

        self.presence_empty_label = QtWidgets.QLabel("Connecte-toi pour voir qui a ScreenPop allumé")
        self.presence_empty_label.setProperty("class", "Hint")

        presence_layout.addWidget(self.presence_title)
        presence_layout.addLayout(self.presence_pills_layout)
        presence_layout.addWidget(self.presence_empty_label)
        presence_layout.addStretch()
        main_layout.addWidget(presence_card)

        # --- Cibles d'affichage (PC & Android TV / Shield) ---
        targets_header = QtWidgets.QLabel("OÙ AFFICHER LES MÉDIAS")
        targets_header.setProperty("class", "SectionTitle")
        main_layout.addWidget(targets_header)

        targets_row = QtWidgets.QHBoxLayout()
        targets_row.setSpacing(12)

        # Carte TV / Shield
        shield_card = QtWidgets.QFrame()
        shield_card.setProperty("class", "Card")
        shield_card.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed
        )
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

        shield_hint = QtWidgets.QLabel("Via TvOverlay (port 5001)")
        shield_hint.setProperty("class", "Hint")

        shield_layout.addLayout(shield_top)
        shield_layout.addLayout(shield_ip_row)
        shield_layout.addWidget(shield_hint)
        shield_layout.addStretch()

        # Carte PC (jamais écrasée au redimensionnement)
        pc_card = QtWidgets.QFrame()
        pc_card.setProperty("class", "Card")
        pc_card.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed
        )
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

        sound_row = QtWidgets.QHBoxLayout()
        sound_row.setSpacing(8)
        self.pc_sound_check = QtWidgets.QCheckBox("🔊 Son")
        self.pc_sound_check.toggled.connect(self._on_audio_changed)

        self.pc_vol_slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.pc_vol_slider.setRange(0, 100)
        self.pc_vol_slider.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.pc_vol_slider.valueChanged.connect(self._on_audio_changed)

        self.pc_vol_label = QtWidgets.QLabel("80 %")
        self.pc_vol_label.setProperty("class", "Hint")
        self.pc_vol_label.setFixedWidth(38)
        self.pc_vol_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)

        sound_row.addWidget(self.pc_sound_check)
        sound_row.addWidget(self.pc_vol_slider, stretch=1)
        sound_row.addWidget(self.pc_vol_label)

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
        self.reset_pos_btn.setToolTip("Réinitialiser taille et position")
        self.reset_pos_btn.setFixedWidth(34)
        self.reset_pos_btn.setStyleSheet("padding: 6px 0px;")
        self.reset_pos_btn.clicked.connect(self._reset_pc_position)

        calib_row.addWidget(self.calibrate_btn, stretch=1)
        calib_row.addWidget(self.reset_pos_btn)

        self.pc_calib_label = QtWidgets.QLabel("")
        self.pc_calib_label.setProperty("class", "Hint")

        pc_layout.addLayout(pc_top)
        pc_layout.addLayout(sound_row)
        pc_layout.addLayout(size_row)
        pc_layout.addLayout(calib_row)
        pc_layout.addWidget(self.pc_calib_label)

        targets_row.addWidget(shield_card, stretch=1, alignment=QtCore.Qt.AlignmentFlag.AlignTop)
        targets_row.addWidget(pc_card, stretch=1, alignment=QtCore.Qt.AlignmentFlag.AlignTop)
        main_layout.addLayout(targets_row)

        # --- Réglages rapides & Tests ---
        settings_card = QtWidgets.QFrame()
        settings_card.setProperty("class", "Card")
        settings_card.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed
        )
        settings_layout = QtWidgets.QVBoxLayout(settings_card)
        settings_layout.setContentsMargins(14, 10, 14, 10)
        settings_layout.setSpacing(10)

        row1 = QtWidgets.QHBoxLayout()
        row1.setSpacing(8)

        lbl_photo = QtWidgets.QLabel("Photo / GIF (s) :")
        self.photo_sec_spin = QtWidgets.QSpinBox()
        self.photo_sec_spin.setRange(1, 60)
        self.photo_sec_spin.valueChanged.connect(self._on_settings_changed)

        lbl_vid_hint = QtWidgets.QLabel("Vidéos : durée réelle")
        lbl_vid_hint.setProperty("class", "Hint")

        lbl_corner = QtWidgets.QLabel("Coin :")
        self.corner_combo = QtWidgets.QComboBox()
        self.corner_combo.setMinimumWidth(145)
        for value, label in CORNER_OPTIONS:
            self.corner_combo.addItem(label, value)
        self.corner_combo.currentIndexChanged.connect(self._on_settings_changed)

        row1.addWidget(lbl_photo)
        row1.addWidget(self.photo_sec_spin)
        row1.addSpacing(8)
        row1.addWidget(lbl_vid_hint)
        row1.addSpacing(8)
        row1.addWidget(lbl_corner)
        row1.addWidget(self.corner_combo, stretch=1)

        row2 = QtWidgets.QHBoxLayout()
        row2.setSpacing(8)
        self.test_img_btn = QtWidgets.QPushButton("🧪 Tester Photo")
        self.test_img_btn.clicked.connect(lambda: self._run_test("image"))
        self.test_vid_btn = QtWidgets.QPushButton("🎬 Tester Vidéo")
        self.test_vid_btn.clicked.connect(lambda: self._run_test("video"))
        self.close_overlay_btn = QtWidgets.QPushButton("⏹ Fermer l'overlay")
        self.close_overlay_btn.clicked.connect(self._manual_close_overlay)
        row2.addWidget(self.test_img_btn)
        row2.addWidget(self.test_vid_btn)
        row2.addStretch()
        row2.addWidget(self.close_overlay_btn)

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
        self.log_view.setMinimumHeight(100)
        self.log_view.setMaximumBlockCount(400)
        main_layout.addWidget(self.log_view, stretch=1)

    def _toggle_pw_visibility(self, visible: bool) -> None:
        self.client_pw_edit.setEchoMode(
            QtWidgets.QLineEdit.EchoMode.Normal
            if visible
            else QtWidgets.QLineEdit.EchoMode.Password
        )

    def _sync_ui_from_config(self) -> None:
        widgets = [
            self.shield_toggle,
            self.shield_ip_edit,
            self.pc_toggle,
            self.pc_sound_check,
            self.pc_vol_slider,
            self.pc_w_spin,
            self.pc_h_spin,
            self.photo_sec_spin,
            self.corner_combo,
            self.client_url_edit,
            self.client_pw_edit,
            self.client_name_edit,
        ]
        for w in widgets:
            w.blockSignals(True)

        self.shield_toggle.setChecked(self.config.enable_shield)
        self.shield_ip_edit.setText(self.config.shield_ip)
        self.pc_toggle.setChecked(self.config.enable_pc)
        self.pc_sound_check.setChecked(self.config.pc_video_sound)
        self.pc_vol_slider.setValue(self.config.pc_video_volume)
        self._refresh_volume_ui()
        self.pc_w_spin.setValue(self.config.pc_overlay_width)
        self.pc_h_spin.setValue(self.config.pc_overlay_height)
        self.photo_sec_spin.setValue(self.config.display_seconds)
        idx = self.corner_combo.findData(self.config.overlay_corner)
        self.corner_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.client_url_edit.setText(self.config.client_server_url)
        self.client_pw_edit.setText(self.config.client_password)
        self.client_name_edit.setText(self.config.client_name)
        self._refresh_calib_label()

        for w in widgets:
            w.blockSignals(False)

    def _on_client_url_edited(self) -> None:
        raw = self.client_url_edit.text().strip()
        ws_url, embedded_pw = parse_invite_string(raw)
        if embedded_pw:
            self.client_url_edit.blockSignals(True)
            self.client_pw_edit.blockSignals(True)
            self.client_url_edit.setText(ws_url)
            self.client_pw_edit.setText(embedded_pw)
            self.client_url_edit.blockSignals(False)
            self.client_pw_edit.blockSignals(False)
            self._append_log("Lien d'invitation reconnu (serveur et mot de passe remplis).")
        self._on_settings_changed()

    def _refresh_calib_label(self) -> None:
        if self.config.pc_overlay_x is not None and self.config.pc_overlay_y is not None:
            pos_txt = f"Position : ({self.config.pc_overlay_x}, {self.config.pc_overlay_y})"
        else:
            pos_txt = "Position : Coin auto"
        self.pc_calib_label.setText(pos_txt)

    def _refresh_volume_ui(self) -> None:
        vol = self.pc_vol_slider.value()
        sound_on = self.pc_sound_check.isChecked()
        self.pc_vol_slider.setEnabled(sound_on)
        self.pc_vol_label.setText(f"{vol} %" if sound_on else "Muet")
        icon = "🔇" if (not sound_on or vol == 0) else "🔉" if vol < 50 else "🔊"
        self.pc_sound_check.setText(f"{icon} Son")

    def _send_live_overlay_cmd(self, command: str) -> None:
        proc = self._overlay_proc
        if proc and proc.poll() is None and proc.stdin:
            try:
                proc.stdin.write((command + "\n").encode("utf-8"))
                proc.stdin.flush()
            except OSError:
                pass

    def _on_audio_changed(self) -> None:
        self._refresh_volume_ui()
        self._on_settings_changed()
        # Applique le volume / muet en temps réel si une vidéo est déjà en cours !
        self._send_live_overlay_cmd(f"sound {1 if self.config.pc_video_sound else 0}")
        self._send_live_overlay_cmd(f"volume {self.config.pc_video_volume}")

    def _on_name_changed(self) -> None:
        self._on_settings_changed()
        if self._client and self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(
                self._client.send_rename(self.config.client_name), self._loop
            )

    def _update_presence_ui(self, users: list[str]) -> None:
        while self.presence_pills_layout.count():
            item = self.presence_pills_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        self.presence_title.setText(f"👥 En ligne ({len(users)}) :")
        if not users:
            self.presence_empty_label.setText(
                "Personne d'autre en ligne"
                if self._running
                else "Connecte-toi pour voir qui a ScreenPop allumé"
            )
            self.presence_empty_label.show()
            return

        self.presence_empty_label.hide()
        for name in users[:8]:
            pill = QtWidgets.QLabel(f"● {name}")
            pill.setStyleSheet(
                "background-color: rgba(35, 165, 90, 42); color: #7ee787; "
                "border: 1px solid rgba(35, 165, 90, 120); border-radius: 10px; "
                "padding: 2px 9px; font-size: 12px; font-weight: 600;"
            )
            self.presence_pills_layout.addWidget(pill)
        if len(users) > 8:
            extra = QtWidgets.QLabel(f"+{len(users) - 8}")
            extra.setProperty("class", "Hint")
            self.presence_pills_layout.addWidget(extra)

    def _on_settings_changed(self) -> None:
        self.config.enable_shield = self.shield_toggle.isChecked()
        self.config.shield_ip = self.shield_ip_edit.text().strip()
        self.config.enable_pc = self.pc_toggle.isChecked()
        self.config.pc_video_sound = self.pc_sound_check.isChecked()
        self.config.pc_video_volume = self.pc_vol_slider.value()
        self.config.pc_overlay_width = self.pc_w_spin.value()
        self.config.pc_overlay_height = self.pc_h_spin.value()
        self.config.display_seconds = self.photo_sec_spin.value()
        self.config.overlay_corner = str(self.corner_combo.currentData())
        self.config.client_server_url = self.client_url_edit.text().strip()
        self.config.client_password = self.client_pw_edit.text().strip()
        self.config.client_name = self.client_name_edit.text().strip()
        self._refresh_calib_label()

        try:
            save_ui_settings_to_env(self.config)
        except OSError as exc:
            self._append_log(f"Impossible de sauvegarder .env : {exc}")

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
        self.power_btn.setText("■  Déconnecter" if is_active else "▶  Se connecter")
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

    def _subprocess_kwargs(self) -> dict[str, object]:
        if sys.platform == "win32":
            return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
        return {}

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

    def _manual_close_overlay(self) -> None:
        if self._overlay_proc and self._overlay_proc.poll() is None:
            self._stop_overlay_process()
            self._append_log("Overlay PC fermé.")

    def _handle_pc_display(self, payload: PcDisplayPayload, cleanup_file: bool) -> None:
        self._stop_overlay_process()
        try:
            suffix = payload.file_path.suffix or ".bin"
            overlay_file = self._test_temp_dir / f"overlay-{uuid.uuid4().hex}{suffix}"
            shutil.copy2(payload.file_path, overlay_file)
            if cleanup_file:
                try:
                    payload.file_path.unlink(missing_ok=True)
                except OSError:
                    pass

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
            cmd.extend(["--volume", str(payload.volume)])

            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, **self._subprocess_kwargs())
            self._overlay_proc = proc

            if payload.done_callback is not None:
                cb = payload.done_callback

                def _watch_proc() -> None:
                    try:
                        proc.wait()
                    finally:
                        cb()

                threading.Thread(target=_watch_proc, daemon=True).start()
        except Exception as exc:
            self._append_log(f"Impossible d'ouvrir l'overlay PC : {exc}")
            if payload.done_callback is not None:
                payload.done_callback()

    def _check_updates(self, manual: bool = False) -> None:
        if self._updating:
            return
        if manual:
            self.check_update_btn.setEnabled(False)
            self._append_log("Vérification des mises à jour sur GitHub...")

        def _worker() -> None:
            try:
                info = check_for_updates()
                self.signals.update_check_signal.emit(info, manual)
            except Exception as exc:
                self.signals.update_check_signal.emit(exc, manual)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_update_check_result(self, result: object, manual: bool) -> None:
        self.check_update_btn.setEnabled(True)
        if isinstance(result, Exception):
            if manual:
                self._append_log(f"Impossible de vérifier les mises à jour : {result}")
            return
        if not isinstance(result, UpdateInfo):
            return

        if result.available:
            msg = result.commit_message
            if len(msg) > 48:
                msg = msg[:47] + "…"
            summary = f"✨ Mise à jour disponible ({result.remote_sha[:7]})"
            if msg:
                summary += f" : « {msg} »"
            self.update_label.setText(summary)
            self.update_banner.show()
            if manual:
                self._append_log(summary)
        else:
            self.update_banner.hide()
            if manual:
                self._append_log(f"ScreenPop est déjà à jour ({result.remote_sha[:7]}).")

    def _start_update(self) -> None:
        if self._updating:
            return
        self._updating = True
        self.update_now_btn.setEnabled(False)
        self.check_update_btn.setEnabled(False)
        self.update_now_btn.setText("⏳ Mise à jour en cours...")
        self._append_log("Démarrage de la mise à jour de ScreenPop...")

        def _worker() -> None:
            try:
                sha = apply_update(log_cb=lambda m: self.signals.log_signal.emit(m))
                self.signals.update_done_signal.emit(True, sha)
            except Exception as exc:
                self.signals.update_done_signal.emit(False, str(exc))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_update_finished(self, ok: bool, detail: str) -> None:
        self._updating = False
        if not ok:
            self.update_now_btn.setEnabled(True)
            self.check_update_btn.setEnabled(True)
            self.update_now_btn.setText("⬇ Mettre à jour & redémarrer")
            self._append_log(f"Erreur de mise à jour : {detail}")
            return

        self._append_log("Mise à jour terminée ! Redémarrage de ScreenPop...")
        self._stop_overlay_process()
        self._stop_calib_process()
        if self._client and self._loop and self._loop.is_running():
            fut = asyncio.run_coroutine_threadsafe(self._client.stop(), self._loop)
            try:
                fut.result(timeout=2)
            except Exception:
                pass

        try:
            subprocess.Popen(
                [sys.executable, str(PROJECT_DIR / "gui.py")],
                cwd=str(PROJECT_DIR),
                **self._subprocess_kwargs(),
            )
        except Exception as exc:
            self._append_log(f"Redémarrage automatique impossible ({exc}) — relance ScreenPop manuellement.")
            self.update_now_btn.setText("✓ Mis à jour (relance l'appli)")
            return

        QtWidgets.QApplication.quit()

    def _toggle_connection(self) -> None:
        if self._running:
            self._disconnect()
        else:
            self._connect()

    def _connect(self) -> None:
        self._on_client_url_edited()
        if not self.config.client_server_url:
            self._update_status("error", "Adresse serveur manquante")
            self._append_log("Renseigne l'adresse du serveur ScreenPop avant de te connecter.")
            return

        self._update_status("starting", "Connexion au serveur...")
        self._thread = threading.Thread(target=self._run_client_thread, daemon=True)
        self._thread.start()

    def _run_client_thread(self) -> None:
        loop = asyncio.new_event_loop()
        loop.set_default_executor(ThreadPoolExecutor(thread_name_prefix="asyncio"))
        asyncio.set_event_loop(loop)
        self._loop = loop

        client = RelayClient(
            config=self.config,
            on_log=lambda msg: self.signals.log_signal.emit(msg),
            on_status=lambda st, dt: self.signals.status_signal.emit(st, dt),
            on_pc_display=lambda payload: self.signals.pc_display_signal.emit(payload, False),
            on_presence=lambda users: self.signals.presence_signal.emit(users),
        )
        self._client = client

        try:
            loop.run_until_complete(client.run())
        finally:
            loop.close()
            self._client = None
            self._loop = None

    def _disconnect(self) -> None:
        self._append_log("Déconnexion demandée...")
        if self._client and self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(self._client.stop(), self._loop)
        else:
            self._update_status("stopped", "Déconnecté")

    def _run_test(self, media_type: MediaType) -> None:
        url = DEFAULT_TEST_VIDEO if media_type == "video" else DEFAULT_TEST_IMAGE
        if not self.config.enable_shield and not self.config.enable_pc:
            self._append_log("Active au moins une cible (TV ou PC) pour tester !")
            return

        if self._client and self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(
                self._client.enqueue_manual_test(media_type, url), self._loop
            )
            return

        threading.Thread(
            target=self._standalone_test_worker, args=(media_type, url), daemon=True
        ).start()

    def _standalone_test_worker(self, media_type: MediaType, url: str) -> None:
        pc_duration = 0 if media_type == "video" else self.config.display_seconds
        tv_duration = 10 if media_type == "video" else self.config.display_seconds
        dur_label = "durée vidéo" if media_type == "video" else f"{pc_duration}s"
        self.signals.log_signal.emit(f"Lancement d'un test ({media_type}, {dur_label})...")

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
                        author="Test ScreenPop",
                        caption="",
                        duration=pc_duration,
                        corner=self.config.overlay_corner,
                        play_sound=self.config.pc_video_sound,
                        volume=self.config.pc_video_volume,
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
                self.signals.log_signal.emit("Erreur test TV : renseigne d'abord l'IP de ta TV.")
                return
            try:
                payload = {
                    "title": "Test ScreenPop",
                    "message": f"Affichage {media_type}",
                    "appTitle": "Discord",
                    "seconds": tv_duration,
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
                self.signals.log_signal.emit(f"Test envoyé sur la TV ({self.config.shield_ip}).")
            except Exception as exc:
                self.signals.log_signal.emit(f"Erreur test TV : {exc}")

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        self._stop_overlay_process()
        self._stop_calib_process()
        if self._client and self._loop and self._loop.is_running():
            fut = asyncio.run_coroutine_threadsafe(self._client.stop(), self._loop)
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
