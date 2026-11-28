"""Processus indépendant pour l'overlay PC (affichage média et calibration visuelle).

Modes :
  1. Affichage : pc_overlay.py --type image|gif|video --file ... --width 380 --height 300 [--x X --y Y]
  2. Calibration : pc_overlay.py --calibrate --width 380 --height 300 [--x X --y Y] --corner bottom_end
"""

import sys

if hasattr(sys, "set_lazy_imports_filter"):
    sys.set_lazy_imports_filter(lambda *args: False)

import argparse
import json
from pathlib import Path

from PySide6 import QtCore, QtGui, QtMultimedia, QtMultimediaWidgets, QtWidgets

MIN_W, MIN_H = 220, 160
MAX_W, MAX_H = 1400, 1000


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


class PcOverlayWindow(QtWidgets.QWidget):
    """Petite fenêtre flottante style TvOverlay à taille et position calibrables."""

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
        self.setObjectName("PcOverlay")
        self.setWindowTitle("ScreenPop Overlay")
        self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(
            """
            QWidget#PcOverlay {
                background-color: #1b1d22;
                border: 2px solid #5865f2;
                border-radius: 12px;
            }
            QLabel#OverlayBadge {
                background-color: #5865f2;
                color: #ffffff;
                border-radius: 14px;
                font-size: 13px;
                font-weight: 700;
            }
            QLabel#OverlayAuthor {
                color: #ffffff;
                font-size: 13px;
                font-weight: 700;
            }
            QLabel#OverlaySource {
                color: #949ba4;
                font-size: 11px;
            }
            QLabel#OverlayClose {
                color: #949ba4;
                font-size: 16px;
                font-weight: 700;
                padding: 0px 4px;
            }
            QLabel#OverlayCaption {
                color: #dbdee1;
                font-size: 12px;
            }
            """
        )

        card_w = max(MIN_W, min(MAX_W, width))
        card_h = max(MIN_H, min(MAX_H, height))
        self.setFixedSize(card_w, card_h)

        self._file_path = file_path
        self._delete_file = delete_file
        self._movie: QtGui.QMovie | None = None
        self._player: QtMultimedia.QMediaPlayer | None = None
        self._audio_output: QtMultimedia.QAudioOutput | None = None

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        # En-tête compact style TvOverlay
        header_widget = QtWidgets.QWidget(self)
        header_widget.setFixedHeight(32)
        header_row = QtWidgets.QHBoxLayout(header_widget)
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(8)

        author_text = author.strip() or "Discord"
        badge_label = QtWidgets.QLabel(author_text[0].upper())
        badge_label.setObjectName("OverlayBadge")
        badge_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        badge_label.setFixedSize(28, 28)

        text_col = QtWidgets.QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(0)

        author_label = QtWidgets.QLabel(author_text)
        author_label.setObjectName("OverlayAuthor")
        kind_label = "Vidéo" if media_type == "video" else "GIF" if media_type == "gif" else "Photo"
        source_label = QtWidgets.QLabel(f"Discord • {kind_label}")
        source_label.setObjectName("OverlaySource")
        text_col.addWidget(author_label)
        text_col.addWidget(source_label)

        close_label = QtWidgets.QLabel("×")
        close_label.setObjectName("OverlayClose")
        close_label.setAlignment(
            QtCore.Qt.AlignmentFlag.AlignTop | QtCore.Qt.AlignmentFlag.AlignRight
        )

        header_row.addWidget(badge_label)
        header_row.addLayout(text_col, stretch=1)
        header_row.addWidget(close_label)
        layout.addWidget(header_widget)

        caption_extra_h = 0
        if caption.strip():
            caption_label = QtWidgets.QLabel(caption.strip())
            caption_label.setObjectName("OverlayCaption")
            caption_label.setWordWrap(True)
            caption_label.setMaximumHeight(36)
            layout.addWidget(caption_label)
            caption_extra_h = 28

        inner_w = max(120, card_w - 20)
        inner_h = max(80, card_h - 20 - 32 - 8 - caption_extra_h)

        if media_type == "video":
            video_widget = QtMultimediaWidgets.QVideoWidget(self)
            video_widget.setFixedSize(inner_w, inner_h)
            layout.addWidget(video_widget, stretch=1, alignment=QtCore.Qt.AlignmentFlag.AlignCenter)

            self._audio_output = QtMultimedia.QAudioOutput(self)
            self._audio_output.setMuted(not play_sound)
            self._audio_output.setVolume(0.85 if play_sound else 0.0)

            self._player = QtMultimedia.QMediaPlayer(self)
            self._player.setAudioOutput(self._audio_output)
            self._player.setVideoOutput(video_widget)
            self._player.setLoops(QtMultimedia.QMediaPlayer.Loops.Infinite)
            self._player.setSource(QtCore.QUrl.fromLocalFile(str(file_path)))
            self._player.play()
        elif media_type == "gif":
            image_label = QtWidgets.QLabel(self)
            image_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            image_label.setStyleSheet("background-color: #111214; border-radius: 8px;")
            image_label.setFixedSize(inner_w, inner_h)

            movie = QtGui.QMovie(str(file_path))
            movie.jumpToFrame(0)
            frame_size = movie.currentPixmap().size()
            if frame_size.isValid() and frame_size.width() > 0 and frame_size.height() > 0:
                scaled = frame_size.scaled(
                    inner_w, inner_h, QtCore.Qt.AspectRatioMode.KeepAspectRatio
                )
                movie.setScaledSize(scaled)
            image_label.setMovie(movie)
            layout.addWidget(image_label, stretch=1, alignment=QtCore.Qt.AlignmentFlag.AlignCenter)
            self._movie = movie
            movie.start()
        else:
            image_label = QtWidgets.QLabel(self)
            image_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            image_label.setStyleSheet("background-color: #111214; border-radius: 8px;")
            image_label.setFixedSize(inner_w, inner_h)

            pixmap = QtGui.QPixmap(str(file_path))
            if not pixmap.isNull():
                scaled_pm = pixmap.scaled(
                    inner_w,
                    inner_h,
                    QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                    QtCore.Qt.TransformationMode.SmoothTransformation,
                )
                image_label.setPixmap(scaled_pm)
            else:
                image_label.setText("Impossible de charger l'image")
            layout.addWidget(image_label, stretch=1, alignment=QtCore.Qt.AlignmentFlag.AlignCenter)

        if pos_x is not None and pos_y is not None:
            self.move(pos_x, pos_y)
        else:
            x, y = compute_corner_position(corner, card_w, card_h)
            self.move(x, y)

        self._hide_timer = QtCore.QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.dismiss)
        self._hide_timer.start(max(1, duration) * 1000)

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
    """Fenêtre interactive pour déplacer et redimensionner librement l'overlay PC."""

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
        self._result_file = result_file
        self.setObjectName("CalibOverlay")
        self.setWindowTitle("Calibration Overlay PC")
        self.setMinimumSize(MIN_W, MIN_H)
        self.setMaximumSize(MAX_W, MAX_H)
        self.setMouseTracking(True)
        self.setStyleSheet(
            """
            QWidget#CalibOverlay {
                background-color: #1b1d22;
                border: 2px dashed #5865f2;
                border-radius: 12px;
            }
            QFrame#PreviewZone {
                background-color: #111214;
                border: 1px dashed #4e5058;
                border-radius: 8px;
            }
            QLabel#CalibTitle {
                color: #ffffff;
                font-size: 13px;
                font-weight: 700;
            }
            QLabel#CalibInfo {
                color: #dbdee1;
                font-size: 12px;
                font-weight: 600;
            }
            QLabel#CalibHint {
                color: #949ba4;
                font-size: 11px;
            }
            QPushButton {
                background-color: #383a40;
                color: #ffffff;
                border: none;
                border-radius: 6px;
                padding: 5px 10px;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #464950;
            }
            QPushButton#SaveBtn {
                background-color: #23a55a;
            }
            QPushButton#SaveBtn:hover {
                background-color: #1f9350;
            }
            """
        )

        self._drag_mode: str | None = None
        self._drag_start_global = QtCore.QPoint()
        self._start_geo = QtCore.QRect()

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 8)
        layout.setSpacing(6)

        header = QtWidgets.QHBoxLayout()
        title = QtWidgets.QLabel("📐 Calibration de l'overlay PC")
        title.setObjectName("CalibTitle")
        header.addWidget(title)
        header.addStretch()
        layout.addLayout(header)

        preview = QtWidgets.QFrame(self)
        preview.setObjectName("PreviewZone")
        preview_layout = QtWidgets.QVBoxLayout(preview)
        preview_layout.setContentsMargins(8, 8, 8, 8)
        preview_layout.setSpacing(4)
        preview_layout.addStretch()

        self._info_label = QtWidgets.QLabel("")
        self._info_label.setObjectName("CalibInfo")
        self._info_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)

        hint_label = QtWidgets.QLabel(
            "Glisse pour déplacer • Tire les bords / le coin ◢ pour redimensionner\n"
            "(Flèches clavier = ajustement fin • Entrée = valider)"
        )
        hint_label.setObjectName("CalibHint")
        hint_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        hint_label.setWordWrap(True)

        preview_layout.addWidget(self._info_label)
        preview_layout.addWidget(hint_label)
        preview_layout.addStretch()
        layout.addWidget(preview, stretch=1)

        btn_row = QtWidgets.QHBoxLayout()
        btn_row.setSpacing(6)

        save_btn = QtWidgets.QPushButton("✅ Enregistrer")
        save_btn.setObjectName("SaveBtn")
        save_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        save_btn.clicked.connect(self._save)

        auto_btn = QtWidgets.QPushButton("↺ Coin auto")
        auto_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        auto_btn.clicked.connect(self._reset_pos)

        cancel_btn = QtWidgets.QPushButton("Annuler")
        cancel_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self._cancel)

        grip = QtWidgets.QSizeGrip(self)
        grip.setFixedSize(16, 16)

        btn_row.addWidget(save_btn)
        btn_row.addWidget(auto_btn)
        btn_row.addWidget(cancel_btn)
        btn_row.addStretch()
        btn_row.addWidget(grip, alignment=QtCore.Qt.AlignmentFlag.AlignBottom | QtCore.Qt.AlignmentFlag.AlignRight)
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
        self._info_label.setText(
            f"Taille : {self.width()} × {self.height()} px   •   Position : ({self.x()}, {self.y()})"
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
    parser.add_argument("--type", choices=["image", "gif", "video"], default="image")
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
    parser.add_argument("--delete-file", action="store_true")
    parser.add_argument("--result-file", default="")
    args = parser.parse_args()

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
        delete_file=args.delete_file,
    )
    overlay.show()
    overlay.raise_()
    app.exec()


if __name__ == "__main__":
    main()
