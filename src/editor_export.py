"""Export selected parts of the current draft as PDF."""

from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

from PySide6.QtCore import QEventLoop, QProcess, Qt
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QMessageBox,
    QProgressDialog, QRadioButton, QVBoxLayout,
)

from forms import DEFAULT_DESIGNATION, PDF_PARTS
from inputs import extract_inputs


def proposed_names(text):
    _, metadata, _ = extract_inputs(text)
    designation = metadata.get("doc_designation", "")
    if not isinstance(designation, str):
        raise ValueError("Обозначение документа должно быть строкой.")
    base = re.sub(r"\s*-(?:ТЛ|ЗД|ПЗ)$", "", designation.strip(), flags=re.IGNORECASE)
    base = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", base).strip(" .") or DEFAULT_DESIGNATION
    return {part: f"{base}-{suffix}.pdf" for part, (_, suffix) in PDF_PARTS.items()}


class ExportOptions(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Экспорт PDF")
        layout = QVBoxLayout(self)
        self.parts = {}
        for part, (label, _) in PDF_PARTS.items():
            box = QCheckBox(label)
            box.setChecked(True)
            layout.addWidget(box)
            self.parts[part] = box
        self.combined = QRadioButton("Один PDF")
        self.separate = QRadioButton("Отдельный PDF для каждой части")
        self.combined.setChecked(True)
        layout.addSpacing(8)
        layout.addWidget(self.combined)
        layout.addWidget(self.separate)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("Сохранить…")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        for box in self.parts.values():
            box.toggled.connect(lambda: buttons.button(QDialogButtonBox.Save).setEnabled(bool(self.selected())))

    def selected(self):
        return [part for part, box in self.parts.items() if box.isChecked()]


def choose_targets(parent, base, names, parts, split):
    if split and len(parts) > 1:
        directory = QFileDialog.getExistingDirectory(parent, "Папка для файлов PDF", str(base))
        if not directory:
            return {}
        targets = {part: Path(directory) / names[part] for part in parts}
        existing = [path.name for path in targets.values() if path.exists()]
        if existing and QMessageBox.question(
                parent, "Заменить файлы PDF?", "\n".join(existing),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return {}
        return targets

    suggested = "note" if "note" in parts else parts[0]
    dialog = QFileDialog(parent, "Сохранить PDF", str(base / names[suggested]), "PDF (*.pdf)")
    dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
    dialog.setDefaultSuffix("pdf")
    if not dialog.exec():
        return {}
    target = Path(dialog.selectedFiles()[0])
    if target.suffix.lower() != ".pdf":
        raise ValueError("Укажите расширение .pdf.")
    return {"combined": target}


def run_converter(parent, converter, arguments):
    process = QProcess(parent)
    loop = QEventLoop()
    process.finished.connect(loop.quit)

    def quit_if_failed(error):
        if error == QProcess.FailedToStart:
            loop.quit()

    process.errorOccurred.connect(quit_if_failed)
    progress = QProgressDialog("Сборка PDF…", "Отмена", 0, 0, parent)
    progress.setWindowTitle("Экспорт PDF")
    progress.setWindowModality(Qt.WindowModal)
    progress.setAutoClose(False)
    progress.canceled.connect(process.kill)
    try:
        process.start(sys.executable, [str(converter), *arguments])
        if process.state() != QProcess.NotRunning:
            progress.show()
            loop.exec()
        if progress.wasCanceled():
            return False
        if process.error() == QProcess.FailedToStart:
            raise ValueError(f"Не удалось запустить конвертер\n{process.errorString()}")
        if process.exitCode() or process.exitStatus() != QProcess.NormalExit:
            errors = bytes(process.readAllStandardError()).decode("utf-8", errors="replace").strip()
            raise ValueError(errors or "Ошибка сборки PDF.")
        return True
    finally:
        progress.close()
        progress.deleteLater()
        process.deleteLater()


def build_export(parent, converter, text, base, flags, parts, targets):
    """Render into the destination filesystem, then install the finished files."""
    for target in targets.values():
        if target.is_symlink() or target.is_dir():
            raise ValueError(f"Нельзя сохранить PDF по пути {target}.")
    directory = next(iter(targets.values())).parent
    with TemporaryDirectory(prefix=".sto-export-", dir=directory, ignore_cleanup_errors=True) as temp:
        staging = Path(temp)
        snapshot = staging / "draft.md"
        snapshot.write_text(text, encoding="utf-8")
        arguments = [str(snapshot), "--base-dir", str(base), "--pdf-parts", *parts, *flags]
        if "combined" in targets:
            arguments += ["-o", str(staging / "combined.pdf")]
        else:
            arguments += ["--split-pdf", "-o", str(staging)]
        if not run_converter(parent, converter, arguments):
            return False
        for part, target in targets.items():
            (staging / f"{part}.pdf").replace(target)
    return True
