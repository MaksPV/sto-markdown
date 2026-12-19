"""Markdown highlighting for the source panel."""

import re

from PySide6.QtCore import QRegularExpression
from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")


class MarkdownHighlighter(QSyntaxHighlighter):
    def __init__(self, edit):
        super().__init__(edit.document())
        dark = edit.palette().base().color().lightness() < 128
        self.heading = self.make_format("#8cc8ff" if dark else "#174d83", bold=True)
        self.marker = self.make_format("#cfadff" if dark else "#633689")
        self.link = self.make_format("#7ad6ca" if dark else "#006b5c")
        self.code = self.make_format("#f7bc84" if dark else "#8a410c")
        self.emphasis = self.make_format(bold=True)
        self.italic = self.make_format(italic=True)
        self.rules = [
            (r"^ {0,3}#{1,6}(?:[ \t].*|$)|^ {0,3}(?:=+|-+)[ \t]*$", self.heading),
            (r"^\s*(?:>+|[-+*]|\d+[.)])(?=\s)|\|", self.marker),
            (r"\*\*\S.*?\*\*|__\S.*?__", self.emphasis),
            (r"(?<!\*)\*(?![\s*])[^*]+\*(?!\*)|(?<!\w)_(?![\s_])[^_]+_(?!\w)", self.italic),
            (r"!?\[[^\]\n]+\]\([^\n]*?\)|\[@[^\]\n]+\]|\[\^[^\]\n]+\]", self.link),
            (r"\{(?::\s*)?#[\w:.-]+[^{}]*\}|\[(?:TOC)\]|\\newpage\b|</?(?:sub|sup|span|br)\b[^>]*>", self.marker),
            (r"(`+)[^`]+\1", self.code),
        ]
        self.rules = [(QRegularExpression(pattern), style) for pattern, style in self.rules]

    @staticmethod
    def make_format(color=None, *, bold=False, italic=False):
        style = QTextCharFormat()
        if color:
            style.setForeground(QColor(color))
        if bold:
            style.setFontWeight(QFont.Weight.Bold)
        if italic:
            style.setFontItalic(True)
        return style

    def highlightBlock(self, text):
        self.setCurrentBlockState(0)
        fence = FENCE.match(text)
        state = self.previousBlockState()
        # The state records the opening fence character and length.
        if state > 0:
            character = "~" if state % 2 else "`"
            if (fence and fence[1][0] == character and len(fence[1]) >= state // 2
                    and not fence[2].strip()):
                self.setFormat(0, self.currentBlock().length() - 1, self.marker)
            else:
                self.setCurrentBlockState(state)
                self.setFormat(0, self.currentBlock().length() - 1, self.code)
            return
        if fence:
            self.setCurrentBlockState(2 * len(fence[1]) + (fence[1][0] == "~"))
            self.setFormat(0, self.currentBlock().length() - 1, self.marker)
            return
        for pattern, style in self.rules:
            matches = pattern.globalMatch(text)
            while matches.hasNext():
                match = matches.next()
                self.setFormat(match.capturedStart(), match.capturedLength(), style)
