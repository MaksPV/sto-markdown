"""Export selected parts of the current draft as PDF or DOCX."""

from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

from PySide6.QtCore import QEventLoop, QProcess, Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QMessageBox,
    QProgressDialog, QRadioButton, QVBoxLayout,
)

import course_pack
from forms import PDF_PARTS, designation_for
from inputs import extract_inputs
from project_sheets import extract_sheets
from work_types import WORKS, document_type


def proposed_names(text):
    body, metadata, _ = extract_inputs(text)
    kind = document_type(metadata)
    if kind == "lab":
        name = "ЛР " + str(metadata.get("lab_number", "")) + " " + str(metadata.get("discipline", ""))
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
        return {"title": name + " — титул.pdf", "note": name + ".pdf"}
    designation = metadata.get("doc_designation", "")
    if not isinstance(designation, str):
        raise ValueError("Обозначение документа должно быть строкой.")
    base = re.sub(r"\s*-(?:ТЛ|ЗД|ПЗ)$", "", designation_for(kind, designation), flags=re.IGNORECASE)
    base = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", base).strip(" .") or designation_for(kind, "")
    _, sheets = extract_sheets(body, WORKS[kind].project)
    names = {part: (base.rsplit(" ", 1)[0] + " 2D.pdf" if part == "drawings" else f"{base}-{suffix}.pdf")
            for part, (_, suffix) in PDF_PARTS.items() if part not in course_pack.PARTS
            and (sheets or part not in ("inventory", "drawings"))}
    if kind == "course":
        for key, (_, suffix) in course_pack.PARTS.items():
            names[key] = base.rsplit(" ", 1)[0] + " " + suffix + ".pdf"
    return names


class ExportOptions(QDialog):
    def __init__(self, parent, *, lab=False, sheets=False, course=False):
        super().__init__(parent)
        self.setWindowTitle("Экспорт")
        layout = QVBoxLayout(self)
        self.format_box = QComboBox()
        self.format_box.addItems(["PDF", "DOCX"])
        layout.addWidget(self.format_box)
        self.parts = {}
        for part, (label, _) in PDF_PARTS.items():
            if part in ("inventory", "drawings") and not sheets:
                continue
            if part in course_pack.PARTS and not course:
                continue
            if lab and part == "assignment":
                continue
            box = QCheckBox("Текст отчёта" if lab and part == "note" else label)
            box.setChecked(part not in course_pack.PARTS)
            layout.addWidget(box)
            self.parts[part] = box
        self.combined = QRadioButton("Один файл")
        self.separate = QRadioButton("Отдельный файл для каждой части")
        self.combined.setChecked(True)
        layout.addSpacing(8)
        layout.addWidget(self.combined)
        layout.addWidget(self.separate)
        self.duplex = QCheckBox("Двусторонняя печать")
        layout.addWidget(self.duplex)
        self.duplex.setVisible(not lab)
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
    suffix = Path(names[parts[0]]).suffix
    fmt = suffix[1:].upper()
    if split and len(parts) > 1:
        directory = QFileDialog.getExistingDirectory(parent, f"Папка для файлов {fmt}", str(base))
        if not directory:
            return {}
        targets = {part: Path(directory) / names[part] for part in parts}
        existing = [path.name for path in targets.values() if path.exists()]
        if existing and QMessageBox.question(
                parent, f"Заменить файлы {fmt}?", "\n".join(existing),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return {}
        return targets

    suggested = "note" if "note" in parts else parts[0]
    dialog = QFileDialog(parent, f"Сохранить {fmt}", str(base / names[suggested]), f"{fmt} (*{suffix})")
    dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
    dialog.setDefaultSuffix(suffix[1:])
    if not dialog.exec():
        return {}
    target = Path(dialog.selectedFiles()[0])
    if target.suffix.lower() != suffix:
        raise ValueError(f"Укажите расширение {suffix}.")
    return {"combined": target}


def run_converter(parent, converter, arguments):
    process = QProcess(parent)
    loop = QEventLoop()
    process.finished.connect(loop.quit)

    def quit_if_failed(error):
        if error == QProcess.FailedToStart:
            loop.quit()

    process.errorOccurred.connect(quit_if_failed)
    progress = QProgressDialog("Сборка документа…", "Отмена", 0, 0, parent)
    progress.setWindowTitle("Экспорт")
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
            raise ValueError(errors or "Ошибка сборки документа.")
        return True
    finally:
        progress.close()
        progress.deleteLater()
        process.deleteLater()


def build_export(parent, converter, text, base, flags, parts, targets):
    """Render into the destination filesystem, then install the finished files."""
    for target in targets.values():
        if target.is_symlink() or target.is_dir():
            raise ValueError(f"Нельзя сохранить файл по пути {target}.")
    first = next(iter(targets.values()))
    directory = first.parent
    suffix = first.suffix.lower()
    with TemporaryDirectory(prefix=".sto-export-", dir=directory, ignore_cleanup_errors=True) as temp:
        staging = Path(temp)
        snapshot = staging / "draft.md"
        snapshot.write_text(text, encoding="utf-8")
        arguments = [str(snapshot), "--base-dir", str(base), "--pdf-parts", *parts, *flags]
        if "combined" in targets:
            arguments += ["-o", str(staging / f"combined{suffix}")]
        else:
            arguments += [f"--split-{suffix[1:]}", "-o", str(staging)]
        if not run_converter(parent, converter, arguments):
            return False
        for part, target in targets.items():
            (staging / f"{part}{suffix}").replace(target)
    return True
