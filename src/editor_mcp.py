"""Run a stdio MCP server scoped to one existing Markdown file."""
import argparse
from pathlib import Path
import re

from mcp.server.fastmcp import FastMCP

from mcp.types import InitializedNotification, ToolAnnotations
from mcp_status import Session
from md_document import markdown_path, read, write


GUIDE = Path(__file__).resolve().parents[1] / "docs" / "mcp-guide.md"
INSTRUCTIONS = (
    "Для работы с Markdown СТО вызови get_editing_guide() для знакомства с редактором "
    "или запроси нужную тему. Перед изменениями прочитай read_document() и проверь имя файла. "
    "Для точечной правки используй replace_text с актуальной revision. "
    "write_document заменяет весь сохранённый файл. После записи проверь результат чтением."
)


def guide(topic="start"):
    text = GUIDE.read_text(encoding="utf-8")
    if topic == "all":
        return text
    headings = list(re.finditer(r"^## `([a-z]+)` — (.+)$", text, re.MULTILINE))
    index = "\n".join(f"- `{h[1]}` — {h[2]}" for h in headings)
    for i, heading in enumerate(headings):
        if heading[1] == topic:
            end = headings[i + 1].start() if i + 1 < len(headings) else len(text)
            section = text[heading.start():end].strip()
            if topic == "start":
                section += ('\n\n### Темы get_editing_guide(topic="…")\n\n' + index
                            + '\n- `all` — всё руководство')
            return section
    raise ValueError(f"Выберите тему или all\n{index}")


def server(path, client="stdio"):
    path = markdown_path(path)
    read(path)
    session = Session(path, client)
    app = FastMCP("STO Markdown", instructions=INSTRUCTIONS, lifespan=session.lifespan)
    # FastMCP v1 exposes the initialized notification on its low-level server.
    app._mcp_server.notification_handlers[InitializedNotification] = session.initialized

    @app.tool(annotations=ToolAnnotations(readOnlyHint=True))
    def get_editing_guide(topic: str = "start") -> str:
        """Tutorial for editing STO Markdown. Omit topic for workflow and index.
        Topics: start, text, metadata, references, tables, files, bibliography,
        diagrams, check, example (complete sample document), all.
        """
        return guide(topic)

    @app.resource("sto://guide/editing", mime_type="text/markdown")
    def editing_guide() -> str:
        """Руководство по редактированию СТО с примерами элементов и команд."""
        return guide("all")

    @app.prompt()
    def edit_sto(task: str) -> str:
        """Изменить документ СТО по заданию пользователя с проверкой версии."""
        return (f"{INSTRUCTIONS}\nСохрани остальные данные документа, включая метки и источники. "
                "Укажи, что изменено и что проверено.\n\nЗадание пользователя\n" + task)

    @app.tool()
    def read_document() -> dict[str, str]:
        """Read the saved Markdown and revision. Unsaved GUI edits are private."""
        text, revision = read(path)
        return dict(name=path.name, text=text, revision=revision)

    @app.tool()
    def replace_text(revision: str, old: str, new: str) -> str:
        """Replace one unique literal fragment. Returns the new saved revision."""
        text, current = read(path)
        if current != revision:
            raise ValueError("Stale revision. Call read_document again.")
        if not old or text.find(old) == -1 or text.find(old) != text.rfind(old):
            raise ValueError("Provide a nonempty fragment matching exactly once.")
        return write(path, text.replace(old, new, 1), revision)

    @app.tool()
    def write_document(revision: str, text: str) -> str:
        """Replace the entire saved Markdown at the given revision. Returns new revision."""
        return write(path, text, revision)

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("document")
    parser.add_argument("--client", default="stdio")
    args = parser.parse_args()
    server(args.document, args.client).run(transport="stdio")
