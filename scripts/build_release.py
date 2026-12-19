"""Build the standalone STO source distribution from an explicit file list."""

import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
FILES = """
README.md EDITOR.md SKILL.md docs/mcp-guide.md
requirements.txt requirements-editor.txt package.json package-lock.json .gitignore
scripts/build_release.py launch.sh launch.ps1
assets/frames/frame.svg
assets/fonts/GOST_A.ttf assets/fonts/timesnewromanpsmt.ttf assets/fonts/timesnewromanps_italicmt.ttf
assets/styles/forms.css assets/styles/stamps.css assets/styles/tgtu_style_framed.css
samples/example.md samples/single.md samples/references.md samples/diagrams.md
samples/example_figure.svg samples/example_inline.svg
src/bibliography.py src/diagrams.py src/editor.py src/editor_connections.py
src/editor_diagrams.py src/editor_mcp.py src/editor_project.py src/editor_sources.py
src/editor_sync.py src/forms.py src/inputs.py src/links.py src/main.py
src/mcp_config.py src/mcp_status.py src/md_document.py src/preview_map.py
src/references.py src/render_mermaid.mjs src/typography.py
tests/test_diagrams.py tests/test_editor.py tests/test_pdf.py tests/test_references.py
""".split()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-o", type=Path, default=ROOT / "dist/sto-markdown.zip")
    output = parser.parse_args().o
    for name in FILES:
        path = ROOT / name
        if not path.is_file() or path.resolve() != path:
            parser.error(f"Missing file or symlink: {name}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb") as stream, ZipFile(stream, "w", ZIP_DEFLATED) as archive:
        for name in sorted(FILES):
            archive.write(ROOT / name, f"sto-markdown/{name}")
    print(output.resolve())


if __name__ == "__main__":
    main()
