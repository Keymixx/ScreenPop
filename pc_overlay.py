"""Processus indépendant pour l'overlay PC (effet glass flouté ajusté au média + calibration).

Modes :
  1. Affichage : pc_overlay.py --type image|gif|video --file ... --width 380 --height 300 [--x X --y Y]
  2. Calibration : pc_overlay.py --calibrate --width 380 --height 300 [--x X --y Y] --corner bottom_end
"""

import sys

if hasattr(sys, "set_lazy_imports_filter"):
    sys.set_lazy_imports_filter(lambda *args: False)

import argparse
import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

from PySide6 import QtCore, QtGui, QtMultimedia, QtWidgets

MIN_W, MIN_H = 220, 160
MAX_W, MAX_H = 1400, 1000
FRAME_PAD = 5
HEADER_H = 22
HEADER_GAP = 4


def compute_corner_position(corner: str, width: int, height: int, margin: int = 20) -> tuple[int, int]:
    screen = QtGui.QGuiApplication.primaryScreen()
    if not screen:
        return margin, margin
    geo = screen.availableGeometry()
    if corner == "top_start":
        return geo.left() + margin, geo.top() + margin
    if corner == "top_end":
        return geo.right() - width - margin, geo.top() + margin
    if corner == "bottom_start":
        return geo.left() + margin, geo.bottom() - height - margin
    return geo.right() - width - margin, geo.bottom() - height - margin


def prefer_xwayland() -> None:
    """Sous Linux/Wayland, force XWayland (xcb) : Wayland interdit de placer une fenêtre
    aux coordonnées calibrées. Appliqué ici pour fonctionner même si la GUI n'a pas été
    lancée via start.sh."""
    if (
        sys.platform.startswith("linux")
        and os.environ.get("DISPLAY")
        and not os.environ.get("QT_QPA_PLATFORM")
    ):
        os.environ["QT_QPA_PLATFORM"] = "xcb"


def pin_window_on_hyprland(pid: int) -> None:
    """Épingle l'overlay sous Hyprland pour qu'il apparaisse sur le workspace actif
    (et le suive si on change de workspace pendant l'affichage)."""
    if not os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        return
    hyprctl = shutil.which("hyprctl")
    if not hyprctl:
        return

    def run(*cmd: str) -> str:
        return subprocess.run([hyprctl, *cmd], capture_output=True, text=True, timeout=2).stdout

    def find_window() -> dict | None:
        for client in json.loads(run("clients", "-j") or "[]"):
            if client.get("pid") == pid:
                return client
        return None

    def worker() -> None:
        try:
            # hyprctl répond "ok" même si la fenêtre n'existe pas encore : on attend qu'elle soit mappée
            for _ in range(40):
                client = find_window()
                if client is not None:
                    break
                threading.Event().wait(0.05)
            else:
                return
            if client.get("pinned"):
                return
            addr = client["address"]
            # Hyprland >= 0.55 (config Lua), puis dispatcher classique des versions précédentes
            run("dispatch", f'hl.dsp.window.pin({{ action = "enable", window = "address:{addr}" }})')
            client = find_window()
            if client is not None and not client.get("pinned"):
                run("dispatch", "pin", f"address:{addr}")
        except (OSError, subprocess.SubprocessError, ValueError, KeyError):
            pass

    threading.Thread(target=worker, daemon=True).start()


def rounded_pixmap(pixmap: QtGui.QPixmap, radius: int = 12) -> QtGui.QPixmap:
    """Arrondit proprement les coins d'une image ou frame vidéo avec antialiasing."""
    if pixmap.isNull():
        return pixmap
    out = QtGui.QPixmap(pixmap.size())
    out.fill(QtCore.Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(out)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform)
    path = QtGui.QPainterPath()
    path.addRoundedRect(QtCore.QRectF(0, 0, pixmap.width(), pixmap.height()), radius, radius)
    painter.setClipPath(path)
    painter.drawPixmap(0, 0, pixmap)
    painter.end()
    return out


def make_frosted_backdrop(source: QtGui.QPixmap, target_size: QtCore.QSize) -> QtGui.QPixmap:
    """Crée un fond flouté effet verre dépoli en pur Qt (zéro dépendance externe)."""
    if source.isNull() or target_size.width() <= 0 or target_size.height() <= 0:
        return QtGui.QPixmap()
    # Double passe de réduction/agrandissement lissé = flou gaussien rapide et fluide
    small = source.scaled(
        22,
        22,
        QtCore.Qt.AspectRatioMode.IgnoreAspectRatio,
        QtCore.Qt.TransformationMode.SmoothTransformation,
    )
    mid = small.scaled(
        48,
        48,
        QtCore.Qt.AspectRatioMode.IgnoreAspectRatio,
        QtCore.Qt.TransformationMode.SmoothTransformation,
    )
    return mid.scaled(
        target_size,
        QtCore.Qt.AspectRatioMode.IgnoreAspectRatio,
        QtCore.Qt.TransformationMode.SmoothTransformation,
    )


def add_soft_text_shadow(widget: QtWidgets.QWidget) -> None:
    """Ajoute une ombre discrète sous le texte pour rester lisible sur tout fond."""
    shadow = QtWidgets.QGraphicsDropShadowEffect(widget)
    shadow.setBlurRadius(8)
    shadow.setOffset(0, 1)
    shadow.setColor(QtGui.QColor(0, 0, 0, 215))
    widget.setGraphicsEffect(shadow)


class FrostedGlassCard(QtWidgets.QWidget):
    """Cadre arrondi effet blur/glass ultra-discret sans contour blanc marqué."""

    def __init__(self, parent: QtWidgets.QWidget | None = None, radius: int = 16) -> None:
        super().__init__(parent)
        self._radius = radius
        self._backdrop = QtGui.QPixmap()

    def set_backdrop_source(self, pixmap: QtGui.QPixmap) -> None:
        if not pixmap.isNull() and self.width() > 0 and self.height() > 0:
            self._backdrop = make_frosted_backdrop(pixmap, self.size())
            self.update()

    def paintEvent(self, event: QtGui.QPaintEvent) -> None:
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform)

        rect = QtCore.QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        path = QtGui.QPainterPath()
        path.addRoundedRect(rect, self._radius, self._radius)
        painter.setClipPath(path)

        # 1. Effet verre flouté translucide basé sur les teintes du média
        if not self._backdrop.isNull():
            painter.setOpacity(0.46)
            painter.drawPixmap(self.rect(), self._backdrop)
            painter.setOpacity(1.0)

        # 2. Très léger voile glass (quasi transparent, sans teinte noire)
        grad = QtGui.QLinearGradient(0, 0, 0, self.height())
        grad.setColorAt(0.0, QtGui.QColor(255, 255, 255, 34))
        grad.setColorAt(0.25, QtGui.QColor(255, 255, 255, 14))
        grad.setColorAt(1.0, QtGui.QColor(255, 255, 255, 10))
        painter.fillPath(path, grad)

        # 3. Micro-reflet ultra-discret (quasi invisible sur les bords gauche/haut/bas)
        pen = QtGui.QPen(QtGui.QColor(255, 255, 255, 28), 1.0)
        painter.setClipping(False)
        painter.setPen(pen)
        painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
        painter.end()


class PcOverlayWindow(QtWidgets.QWidget):
    """Overlay PC effet glass flouté, ajusté exactement aux proportions du média."""

    _control_cmd = QtCore.Signal(str)

    def __init__(
        self,
        media_type: str,
        file_path: Path,
        author: str,
        caption: str,
        duration: int,
        corner: str,
        width: int,
        height: int,
        pos_x: int | None,
        pos_y: int | None,
        play_sound: bool,
        volume: int,
        delete_file: bool,
    ) -> None:
        flags = (
            QtCore.Qt.WindowType.FramelessWindowHint
            | QtCore.Qt.WindowType.WindowStaysOnTopHint
            | QtCore.Qt.WindowType.WindowDoesNotAcceptFocus
        )
        if QtGui.QGuiApplication.platformName() == "xcb":
            flags |= QtCore.Qt.WindowType.X11BypassWindowManagerHint
        if sys.platform == "win32":
            flags |= QtCore.Qt.WindowType.Tool

        super().__init__(None, flags)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle("ScreenPop Overlay")
        self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)

        self._max_box_w = max(MIN_W, min(MAX_W, width))
        self._max_box_h = max(MIN_H, min(MAX_H, height))
        self._corner = corner
        self._calib_x = pos_x
        self._calib_y = pos_y
        self._has_caption = bool(caption.strip())
        self._caption_h = 22 if self._has_caption else 0

        self._max_media_w = max(120, self._max_box_w - FRAME_PAD * 2)
        self._max_media_h = max(
            80,
            self._max_box_h - FRAME_PAD * 2 - HEADER_H - HEADER_GAP - self._caption_h,
        )
        self._fitted_media_w = self._max_media_w
        self._fitted_media_h = self._max_media_h
        self._video_fitted = False

        self._file_path = file_path
        self._delete_file = delete_file
        self._volume = max(0, min(100, volume))
        self._sound_enabled = play_sound
        self._movie: QtGui.QMovie | None = None
        self._player: QtMultimedia.QMediaPlayer | None = None
        self._audio_output: QtMultimedia.QAudioOutput | None = None
        self._video_sink: QtMultimedia.QVideoSink | None = None
        self._control_cmd.connect(self._apply_control_command)

        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._card = FrostedGlassCard(self, radius=16)
        outer.addWidget(self._card)

        layout = QtWidgets.QVBoxLayout(self._card)
        layout.setContentsMargins(FRAME_PAD, FRAME_PAD, FRAME_PAD, FRAME_PAD)
        layout.setSpacing(HEADER_GAP)

        # En-tête : espaceur gauche 22px + pseudo centré + bouton fermer ✕ discret à droite
        header_row = QtWidgets.QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(4)

        left_spacer = QtWidgets.QWidget(self._card)
        left_spacer.setFixedSize(22, HEADER_H)
        left_spacer.setStyleSheet("background: transparent;")

        author_text = author.strip() or "Discord"
        self._author_label = QtWidgets.QLabel(author_text, self._card)
        self._author_label.setStyleSheet(
            "color: #ffffff; font-size: 12.5px; font-weight: 700; background: transparent; padding: 0px 4px;"
        )
        self._author_label.setAlignment(
            QtCore.Qt.AlignmentFlag.AlignHCenter | QtCore.Qt.AlignmentFlag.AlignVCenter
        )
        self._author_label.setFixedHeight(HEADER_H)
        add_soft_text_shadow(self._author_label)

        close_btn = QtWidgets.QPushButton("✕", self._card)
        close_btn.setFixedSize(22, 22)
        close_btn.setToolTip("Fermer")
        close_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        close_btn.setStyleSheet(
            """
            QPushButton {
                background-color: rgba(0, 0, 0, 55);
                color: rgba(255, 255, 255, 200);
                border: 1px solid rgba(255, 255, 255, 35);
                border-radius: 11px;
                font-size: 11px;
                font-weight: 700;
                padding: 0px;
            }
            QPushButton:hover {
                background-color: rgba(218, 55, 60, 220);
                color: #ffffff;
                border: 1px solid rgba(255, 255, 255, 90);
            }
            """
        )
        close_btn.clicked.connect(self.dismiss)

        header_row.addWidget(left_spacer)
        header_row.addWidget(self._author_label, stretch=1)
        header_row.addWidget(close_btn)
        layout.addLayout(header_row)

        self._caption_label: QtWidgets.QLabel | None = None
        if self._has_caption:
            cap = QtWidgets.QLabel(caption.strip(), self._card)
            cap.setStyleSheet(
                "color: rgba(255, 255, 255, 235); font-size: 11px; font-weight: 500; background: transparent; padding: 0px 4px;"
            )
            cap.setAlignment(QtCore.Qt.AlignmentFlag.AlignHCenter)
            cap.setWordWrap(True)
            cap.setMaximumHeight(self._caption_h)
            add_soft_text_shadow(cap)
            layout.addWidget(cap)
            self._caption_label = cap

        self._media_label = QtWidgets.QLabel(self._card)
        self._media_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self._media_label.setStyleSheet("background: transparent;")
        layout.addWidget(self._media_label, alignment=QtCore.Qt.AlignmentFlag.AlignCenter)

        if media_type == "video":
            self._fit_window_to_media(self._max_media_w, int(self._max_media_w * 9 / 16))
            self._setup_video(file_path, play_sound=play_sound, loop=(duration > 0))
            self._start_stdin_listener()
        elif media_type == "gifv":
            self._fit_window_to_media(self._max_media_w, int(self._max_media_w * 9 / 16))
            self._setup_video(file_path, play_sound=False, loop=True)
        elif media_type == "gif":
            self._setup_gif(file_path)
        else:
            self._setup_image(file_path)

        self._hide_timer = QtCore.QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.dismiss)
        if media_type == "video" and duration <= 0:
            # Les vidéos jouent leur durée naturelle (filet de sécurité 10 min)
            self._hide_timer.start(600 * 1000)
        else:
            self._hide_timer.start(max(1, duration) * 1000)

    def _fit_window_to_media(self, raw_w: int, raw_h: int) -> tuple[int, int]:
        """Adapte exactement la fenêtre glass à la taille du média (dans la limite calibrée)."""
        if raw_w <= 0 or raw_h <= 0:
            scaled_w, scaled_h = self._max_media_w, self._max_media_h
        else:
            scaled = QtCore.QSize(raw_w, raw_h).scaled(
                self._max_media_w,
                self._max_media_h,
                QtCore.Qt.AspectRatioMode.KeepAspectRatio,
            )
            scaled_w, scaled_h = max(80, scaled.width()), max(60, scaled.height())

        self._fitted_media_w = scaled_w
        self._fitted_media_h = scaled_h
        self._media_label.setFixedSize(scaled_w, scaled_h)

        # Largeur minimale discrète uniquement pour ne pas couper un pseudo + bouton fermer
        min_text_w = min(self._max_box_w, self._author_label.sizeHint().width() + FRAME_PAD * 2 + 60)
        card_w = max(scaled_w + FRAME_PAD * 2, min_text_w)
        card_h = scaled_h + FRAME_PAD * 2 + HEADER_H + HEADER_GAP + self._caption_h

        self._card.setFixedSize(card_w, card_h)
        self.setFixedSize(card_w, card_h)

        if self._calib_x is not None and self._calib_y is not None:
            # Centre la fenêtre ajustée à l'intérieur du cadre calibré
            x = self._calib_x + (self._max_box_w - card_w) // 2
            y = self._calib_y + (self._max_box_h - card_h) // 2
            self.move(x, y)
        else:
            x, y = compute_corner_position(self._corner, card_w, card_h)
            self.move(x, y)

        return scaled_w, scaled_h

    def _setup_image(self, file_path: Path) -> None:
        pixmap = QtGui.QPixmap(str(file_path))
        if not pixmap.isNull():
            w, h = self._fit_window_to_media(pixmap.width(), pixmap.height())
            scaled = pixmap.scaled(
                w,
                h,
                QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                QtCore.Qt.TransformationMode.SmoothTransformation,
            )
            self._card.set_backdrop_source(scaled)
            self._media_label.setPixmap(rounded_pixmap(scaled, radius=12))
        else:
            self._fit_window_to_media(260, 140)
            self._media_label.setText("Impossible de charger l'image")

    def _setup_gif(self, file_path: Path) -> None:
        movie = QtGui.QMovie(str(file_path))
        movie.jumpToFrame(0)
        first = movie.currentPixmap()
        if not first.isNull():
            self._fit_window_to_media(first.width(), first.height())
            self._card.set_backdrop_source(first)
        else:
            self._fit_window_to_media(self._max_media_w, self._max_media_h)

        def on_frame(_: int) -> None:
            pm = movie.currentPixmap()
            if pm.isNull():
                return
            scaled = pm.scaled(
                self._fitted_media_w,
                self._fitted_media_h,
                QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                QtCore.Qt.TransformationMode.SmoothTransformation,
            )
            self._media_label.setPixmap(rounded_pixmap(scaled, radius=12))

        movie.frameChanged.connect(on_frame)
        self._movie = movie
        movie.start()
        on_frame(0)

    def _setup_video(self, file_path: Path, play_sound: bool, loop: bool = False) -> None:
        self._audio_output = QtMultimedia.QAudioOutput(self)
        self._sound_enabled = play_sound
        self._apply_audio_state()

        self._video_sink = QtMultimedia.QVideoSink(self)
        self._video_sink.videoFrameChanged.connect(self._on_video_frame)

        self._player = QtMultimedia.QMediaPlayer(self)
        self._player.setAudioOutput(self._audio_output)
        self._player.setVideoSink(self._video_sink)
        self._apply_audio_state()
        self._player.setLoops(
            QtMultimedia.QMediaPlayer.Loops.Infinite if loop else 1
        )
        self._player.mediaStatusChanged.connect(self._on_media_status_changed)
        self._player.errorOccurred.connect(self._on_video_error)
        self._player.setSource(QtCore.QUrl.fromLocalFile(str(file_path)))
        self._player.play()

    def _apply_audio_state(self) -> None:
        if not self._audio_output:
            return
        muted = (not self._sound_enabled) or self._volume <= 0
        self._audio_output.setMuted(muted)
        self._audio_output.setVolume(0.0 if muted else self._volume / 100.0)

    def _on_media_status_changed(self, status: QtMultimedia.QMediaPlayer.MediaStatus) -> None:
        if status == QtMultimedia.QMediaPlayer.MediaStatus.LoadedMedia:
            self._apply_audio_state()
        elif status == QtMultimedia.QMediaPlayer.MediaStatus.EndOfMedia:
            if self._player and self._player.loops() != QtMultimedia.QMediaPlayer.Loops.Infinite:
                self.dismiss()

    def _start_stdin_listener(self) -> None:
        if sys.stdin is None:
            return

        def _reader() -> None:
            try:
                for line in sys.stdin:
                    cmd = line.strip()
                    if cmd:
                        self._control_cmd.emit(cmd)
            except Exception:
                pass

        threading.Thread(target=_reader, daemon=True).start()

    def _apply_control_command(self, cmd: str) -> None:
        parts = cmd.split()
        if len(parts) != 2:
            return
        action, raw_val = parts[0], parts[1]
        if action == "volume":
            try:
                self._volume = max(0, min(100, int(raw_val)))
                self._apply_audio_state()
            except ValueError:
                pass
        elif action == "sound":
            self._sound_enabled = raw_val in ("1", "true", "on")
            self._apply_audio_state()

    def wheelEvent(self, event: QtGui.QWheelEvent) -> None:
        if self._audio_output is not None:
            delta = event.angleDelta().y()
            step = 10 if delta > 0 else -10
            self._volume = max(0, min(100, self._volume + step))
            if self._volume > 0:
                self._sound_enabled = True
            self._apply_audio_state()
            event.accept()
            return
        super().wheelEvent(event)

    def _on_video_error(self, *args: object) -> None:
        QtCore.QTimer.singleShot(1500, self.dismiss)

    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:
        if event.key() == QtCore.Qt.Key.Key_Escape:
            self.dismiss()
            return
        super().keyPressEvent(event)

    def _on_video_frame(self, frame: QtMultimedia.QVideoFrame) -> None:
        if not frame.isValid():
            return
        img = frame.toImage()
        if img.isNull():
            return
        pm_raw = QtGui.QPixmap.fromImage(img)
        if not self._video_fitted:
            self._video_fitted = True
            self._fit_window_to_media(pm_raw.width(), pm_raw.height())
            self._card.set_backdrop_source(pm_raw)
        scaled = pm_raw.scaled(
            self._fitted_media_w,
            self._fitted_media_h,
            QtCore.Qt.AspectRatioMode.KeepAspectRatio,
            QtCore.Qt.TransformationMode.SmoothTransformation,
        )
        self._media_label.setPixmap(rounded_pixmap(scaled, radius=12))

    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        self.dismiss()
        super().mousePressEvent(event)

    def dismiss(self) -> None:
        self._hide_timer.stop()
        if self._movie:
            self._movie.stop()
            self._movie.deleteLater()
            self._movie = None
        if self._player:
            self._player.stop()
            self._player.setSource(QtCore.QUrl())
        if self._delete_file:
            try:
                self._file_path.unlink(missing_ok=True)
            except OSError:
                pass
        self.close()
        QtWidgets.QApplication.quit()


class CalibrationWindow(QtWidgets.QWidget):
    """Fenêtre interactive effet glass pour calibrer la zone max et la position de l'overlay PC."""

    RESIZE_MARGIN = 16

    def __init__(
        self,
        width: int,
        height: int,
        pos_x: int | None,
        pos_y: int | None,
        corner: str,
        result_file: Path | None = None,
    ) -> None:
        flags = (
            QtCore.Qt.WindowType.FramelessWindowHint
            | QtCore.Qt.WindowType.WindowStaysOnTopHint
        )
        super().__init__(None, flags)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._result_file = result_file
        self.setWindowTitle("Calibration ScreenPop")
        self.setMinimumSize(MIN_W, MIN_H)
        self.setMaximumSize(MAX_W, MAX_H)
        self.setMouseTracking(True)

        self._drag_mode: str | None = None
        self._drag_start_global = QtCore.QPoint()
        self._start_geo = QtCore.QRect()

        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        card = QtWidgets.QFrame(self)
        card.setObjectName("CalibCard")
        card.setStyleSheet(
            """
            QFrame#CalibCard {
                background-color: qlineargradient(
                    x1: 0, y1: 0, x2: 0, y2: 1,
                    stop: 0 rgba(255, 255, 255, 52),
                    stop: 1 rgba(255, 255, 255, 20)
                );
                border: 1px dashed rgba(255, 255, 255, 110);
                border-radius: 16px;
            }
            QFrame#PreviewZone {
                background-color: rgba(0, 0, 0, 35);
                border: 1px dashed rgba(255, 255, 255, 55);
                border-radius: 12px;
            }
            QLabel#CalibTitle {
                color: #ffffff;
                font-size: 12.5px;
                font-weight: 700;
                background: transparent;
            }
            QLabel#CalibInfo {
                color: #ffffff;
                font-size: 12px;
                font-weight: 700;
                background: transparent;
            }
            QLabel#CalibHint {
                color: rgba(255, 255, 255, 220);
                font-size: 11px;
                background: transparent;
            }
            QPushButton {
                background-color: rgba(20, 22, 28, 145);
                color: #ffffff;
                border: 1px solid rgba(255, 255, 255, 65);
                border-radius: 7px;
                padding: 4px 8px;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: rgba(35, 38, 48, 185);
            }
            QPushButton#SaveBtn {
                background-color: rgba(35, 165, 90, 225);
                border: 1px solid rgba(255, 255, 255, 60);
            }
            QPushButton#SaveBtn:hover {
                background-color: rgba(31, 147, 80, 245);
            }
            """
        )
        outer.addWidget(card)

        layout = QtWidgets.QVBoxLayout(card)
        layout.setContentsMargins(8, 6, 8, 8)
        layout.setSpacing(6)

        title = QtWidgets.QLabel("Pseudo (zone max)", card)
        title.setObjectName("CalibTitle")
        title.setAlignment(QtCore.Qt.AlignmentFlag.AlignHCenter)
        add_soft_text_shadow(title)
        layout.addWidget(title)

        preview = QtWidgets.QFrame(card)
        preview.setObjectName("PreviewZone")
        preview_layout = QtWidgets.QVBoxLayout(preview)
        preview_layout.setContentsMargins(8, 8, 8, 8)
        preview_layout.setSpacing(4)
        preview_layout.addStretch()

        self._info_label = QtWidgets.QLabel("")
        self._info_label.setObjectName("CalibInfo")
        self._info_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        add_soft_text_shadow(self._info_label)

        self._hint_label = QtWidgets.QLabel(
            "Glisse pour déplacer • Tire les bords / le coin ◢ pour redimensionner\n"
            "L'overlay s'ajustera exactement aux proportions de chaque photo/vidéo"
        )
        self._hint_label.setObjectName("CalibHint")
        self._hint_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self._hint_label.setWordWrap(True)
        add_soft_text_shadow(self._hint_label)

        preview_layout.addWidget(self._info_label)
        preview_layout.addWidget(self._hint_label)
        preview_layout.addStretch()
        layout.addWidget(preview, stretch=1)

        btn_row = QtWidgets.QHBoxLayout()
        btn_row.setSpacing(4)

        save_btn = QtWidgets.QPushButton("✓ OK")
        save_btn.setObjectName("SaveBtn")
        save_btn.setToolTip("Enregistrer cette taille et position")
        save_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        save_btn.clicked.connect(self._save)

        auto_btn = QtWidgets.QPushButton("↺ Coin")
        auto_btn.setToolTip("Garder la taille et revenir au coin automatique")
        auto_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        auto_btn.clicked.connect(self._reset_pos)

        cancel_btn = QtWidgets.QPushButton("✕")
        cancel_btn.setToolTip("Annuler")
        cancel_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self._cancel)

        grip = QtWidgets.QSizeGrip(card)
        grip.setFixedSize(16, 16)

        btn_row.addWidget(save_btn)
        btn_row.addWidget(auto_btn)
        btn_row.addWidget(cancel_btn)
        btn_row.addStretch()
        btn_row.addWidget(
            grip, alignment=QtCore.Qt.AlignmentFlag.AlignBottom | QtCore.Qt.AlignmentFlag.AlignRight
        )
        layout.addLayout(btn_row)

        init_w = max(MIN_W, min(MAX_W, width))
        init_h = max(MIN_H, min(MAX_H, height))
        self.resize(init_w, init_h)

        if pos_x is not None and pos_y is not None:
            self.move(pos_x, pos_y)
        else:
            x, y = compute_corner_position(corner, init_w, init_h)
            self.move(x, y)

        self._refresh_info()

    def _refresh_info(self) -> None:
        compact = self.width() < 290 or self.height() < 200
        self._hint_label.setVisible(not compact)
        if compact:
            self._info_label.setText(f"{self.width()}×{self.height()} px\n({self.x()}, {self.y()})")
        else:
            self._info_label.setText(
                f"Zone max : {self.width()} × {self.height()} px   •   Position : ({self.x()}, {self.y()})"
            )

    def _hit_test(self, pos: QtCore.QPoint) -> str:
        m = self.RESIZE_MARGIN
        left = pos.x() <= m
        right = pos.x() >= self.width() - m
        top = pos.y() <= m
        bottom = pos.y() >= self.height() - m

        if right and bottom:
            return "br"
        if left and bottom:
            return "bl"
        if right and top:
            return "tr"
        if left and top:
            return "tl"
        if right:
            return "r"
        if left:
            return "l"
        if bottom:
            return "b"
        if top:
            return "t"
        return "move"

    def _cursor_for_mode(self, mode: str) -> QtCore.Qt.CursorShape:
        if mode in ("br", "tl"):
            return QtCore.Qt.CursorShape.SizeFDiagCursor
        if mode in ("bl", "tr"):
            return QtCore.Qt.CursorShape.SizeBDiagCursor
        if mode in ("l", "r"):
            return QtCore.Qt.CursorShape.SizeHorCursor
        if mode in ("t", "b"):
            return QtCore.Qt.CursorShape.SizeVerCursor
        return QtCore.Qt.CursorShape.SizeAllCursor

    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self._drag_mode = self._hit_test(event.position().toPoint())
            self._drag_start_global = event.globalPosition().toPoint()
            self._start_geo = self.geometry()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:
        if self._drag_mode is None:
            mode = self._hit_test(event.position().toPoint())
            self.setCursor(self._cursor_for_mode(mode))
            super().mouseMoveEvent(event)
            return

        delta = event.globalPosition().toPoint() - self._drag_start_global
        geo = QtCore.QRect(self._start_geo)

        if self._drag_mode == "move":
            self.move(geo.topLeft() + delta)
        else:
            if "r" in self._drag_mode:
                new_w = max(MIN_W, min(MAX_W, geo.width() + delta.x()))
                geo.setWidth(new_w)
            if "b" in self._drag_mode:
                new_h = max(MIN_H, min(MAX_H, geo.height() + delta.y()))
                geo.setHeight(new_h)
            if "l" in self._drag_mode:
                new_w = max(MIN_W, min(MAX_W, geo.width() - delta.x()))
                geo.setLeft(geo.right() - new_w + 1)
            if "t" in self._drag_mode:
                new_h = max(MIN_H, min(MAX_H, geo.height() - delta.y()))
                geo.setTop(geo.bottom() - new_h + 1)
            self.setGeometry(geo)

        self._refresh_info()
        event.accept()

    def mouseReleaseEvent(self, event: QtGui.QMouseEvent) -> None:
        self._drag_mode = None
        super().mouseReleaseEvent(event)

    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:
        self._refresh_info()
        super().resizeEvent(event)

    def moveEvent(self, event: QtGui.QMoveEvent) -> None:
        self._refresh_info()
        super().moveEvent(event)

    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:
        step = 10 if (event.modifiers() & QtCore.Qt.KeyboardModifier.ShiftModifier) else 2
        key = event.key()
        if key in (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter):
            self._save()
        elif key == QtCore.Qt.Key.Key_Escape:
            self._cancel()
        elif key == QtCore.Qt.Key.Key_Left:
            self.move(self.x() - step, self.y())
        elif key == QtCore.Qt.Key.Key_Right:
            self.move(self.x() + step, self.y())
        elif key == QtCore.Qt.Key.Key_Up:
            self.move(self.x(), self.y() - step)
        elif key == QtCore.Qt.Key.Key_Down:
            self.move(self.x(), self.y() + step)
        else:
            super().keyPressEvent(event)

    def _emit_result(self, payload: dict[str, object]) -> None:
        encoded = json.dumps(payload)
        if self._result_file is not None:
            try:
                self._result_file.write_text(encoded, encoding="utf-8")
            except OSError:
                pass
        try:
            print(encoded, flush=True)
        except OSError:
            pass

    def _save(self) -> None:
        self._emit_result(
            {
                "action": "save",
                "x": self.x(),
                "y": self.y(),
                "width": self.width(),
                "height": self.height(),
            }
        )
        self.close()
        QtWidgets.QApplication.quit()

    def _reset_pos(self) -> None:
        self._emit_result(
            {
                "action": "reset_pos",
                "width": self.width(),
                "height": self.height(),
            }
        )
        self.close()
        QtWidgets.QApplication.quit()

    def _cancel(self) -> None:
        self.close()
        QtWidgets.QApplication.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--calibrate", action="store_true")
    parser.add_argument("--type", choices=["image", "gif", "gifv", "video"], default="image")
    parser.add_argument("--file", default="")
    parser.add_argument("--author", default="")
    parser.add_argument("--caption", default="")
    parser.add_argument("--duration", type=int, default=5)
    parser.add_argument("--corner", default="bottom_end")
    parser.add_argument("--width", type=int, default=380)
    parser.add_argument("--height", type=int, default=300)
    parser.add_argument("--x", type=int, default=None)
    parser.add_argument("--y", type=int, default=None)
    parser.add_argument("--sound", action="store_true")
    parser.add_argument("--volume", type=int, default=80)
    parser.add_argument("--delete-file", action="store_true")
    parser.add_argument("--result-file", default="")
    args = parser.parse_args()

    prefer_xwayland()
    app = QtWidgets.QApplication([])

    if args.calibrate:
        win = CalibrationWindow(
            width=args.width,
            height=args.height,
            pos_x=args.x,
            pos_y=args.y,
            corner=args.corner,
            result_file=Path(args.result_file) if args.result_file else None,
        )
        win.show()
        win.raise_()
        win.activateWindow()
        sys.exit(app.exec())

    overlay = PcOverlayWindow(
        media_type=args.type,
        file_path=Path(args.file),
        author=args.author,
        caption=args.caption,
        duration=args.duration,
        corner=args.corner,
        width=args.width,
        height=args.height,
        pos_x=args.x,
        pos_y=args.y,
        play_sound=args.sound,
        volume=args.volume,
        delete_file=args.delete_file,
    )
    overlay.show()
    overlay.raise_()
    pin_window_on_hyprland(os.getpid())
    app.exec()


if __name__ == "__main__":
    main()
