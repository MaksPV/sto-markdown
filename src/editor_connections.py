"""Configure project-scoped MCP clients from the editor."""
import shutil

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QGridLayout, QLabel, QMessageBox,
    QPushButton, QVBoxLayout,
)

from mcp_status import connected

COMMANDS = {"OpenCode": "opencode", "Codex": "codex", "Claude Code": "claude",
            "Cursor": "cursor", "Gemini CLI": "gemini"}


class Connections(QDialog):
    def __init__(self, editor):
        super().__init__(editor)
        self.document = editor.path
        self.setWindowTitle("MCP • подключение клиентов")
        self.setMinimumWidth(660)
        layout = QVBoxLayout(self)
        self.live = QLabel()
        self.live.setTextFormat(Qt.PlainText)
        layout.addWidget(self.live)
        file = QLabel(str(self.document))
        file.setTextFormat(Qt.PlainText)
        file.setWordWrap(True)
        file.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(file)
        help_text = QLabel(
            "Настройки будут записаны в папку документа. У выбранных клиентов сервер sto "
            "сможет читать и изменять сохранённый Markdown. Повторная настройка переключит "
            "sto на этот файл. Открывайте папку документа как проект.")
        help_text.setWordWrap(True)
        layout.addWidget(help_text)
        table = QGridLayout()
        layout.addLayout(table)
        self.rows = {}
        for i, (name, command) in enumerate(COMMANDS.items()):
            check = QCheckBox(name)
            check.setChecked(bool(shutil.which(command)))
            file_label, status = QLabel(), QLabel()
            status.setWordWrap(True)
            status.setTextFormat(Qt.PlainText)
            self.rows[name] = check, file_label, status
            for col, widget in enumerate(self.rows[name]):
                table.addWidget(widget, i, col)
        self.legacy = QCheckBox("OpenCode 1.x • использовать старый формат")
        self.legacy.toggled.connect(self.refresh)
        layout.addWidget(self.legacy)
        self.note = QLabel("После настройки перезапустите клиент и при необходимости подтвердите доверие проекту.")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        buttons.addButton("Отключить выбранные", QDialogButtonBox.ActionRole).clicked.connect(
            lambda: self.apply(True))
        buttons.addButton("Настроить выбранные", QDialogButtonBox.ActionRole).clicked.connect(
            lambda: self.apply(False))
        layout.addWidget(buttons)
        self.timer = QTimer(self, interval=1500)
        self.timer.timeout.connect(self.sessions)
        self.timer.start()
        self.sessions()
        self.refresh()

    def sessions(self):
        names = connected(self.document)
        self.live.setText("Подключены • " + ", ".join(names) if names else "Нет активных подключений")

    def refresh(self):
        from mcp_config import settings, entry
        for client, (check, file_label, status) in self.rows.items():
            try:
                path, _, _, _, _, current = settings(self.document, client, self.legacy.isChecked())
                file_label.setText(str(path.relative_to(self.document.parent)))
                expected = entry(client, self.document)
                if current is None:
                    message = "Не настроено"
                elif any(current.get(key) != value for key, value in expected.items()):
                    message = "Другой файл или команда"
                elif current.get("disabled") or current.get("enabled") is False:
                    message = "Отключено в конфиге"
                else:
                    message = "Настроено"
                status.setText(message)
                check.setEnabled(True)
            except (ValueError, OSError, TypeError) as exc:
                status.setText(str(exc)[:130])
                check.setEnabled(False)

    def apply(self, remove):
        from mcp_config import configure
        selected = [name for name, (check, _, _) in self.rows.items()
                    if check.isEnabled() and check.isChecked()]
        if not selected:
            self.note.setText("Отметьте хотя бы один доступный клиент.")
            return
        if remove and QMessageBox.question(
                self, "Отключение MCP", "Удалить запись sto у выбранных клиентов в этой папке?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        errors = []
        for name in selected:
            try:
                configure(self.document, name, self.legacy.isChecked(), remove)
            except (ValueError, OSError, TypeError) as exc:
                errors.append(f"{name} • {exc}")
        self.refresh()
        self.note.setText("Перезапустите клиенты, чтобы применить изменения. Активные сеансы сохраняются до отключения.")
        if errors:
            QMessageBox.warning(self, "Не удалось изменить настройки", "\n".join(errors))


class Indicator(QPushButton):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        self.clicked.connect(self.setup)
        self.timer = QTimer(self, interval=1500)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.refresh()

    def refresh(self):
        names = connected(self.editor.path)
        self.setText(f"● MCP · {len(names)}" if names else "○ MCP · нет подключений")
        self.setStyleSheet("background:#126b59;color:white;padding:5px;border-radius:4px" if names else "")
        self.setToolTip("Настроить подключения MCP" + (" • " + ", ".join(names) if names else ""))

    def setup(self):
        if not self.editor.path:
            self.editor.save_as()
        if self.editor.path:
            try:
                dialog = Connections(self.editor)
            except ImportError as exc:
                return self.editor.error(f"{exc}\nУстановите зависимости из requirements-editor.txt")
            dialog.exec()
            dialog.deleteLater()
