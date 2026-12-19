"""One UTF-8 document shared by the desktop editor and MCP."""
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

from filelock import FileLock


def markdown_path(name):
    path = Path(name).resolve()
    if path.suffix.lower() not in (".md", ".markdown"):
        raise ValueError("Выберите файл .md или .markdown")
    return path


def read(path):
    if path.is_symlink():
        raise ValueError("Файл заменён символической ссылкой")
    data = path.read_bytes()
    return data.decode("utf-8-sig"), sha256(data).hexdigest()


def write(path, text, revision):
    with FileLock(str(path) + ".lock", timeout=2):
        if revision is None:
            with path.open("xb") as stream:
                stream.write(text.encode())
        else:
            if read(path)[1] != revision:
                raise ValueError("Документ изменён. Перечитайте файл или сохраните копию.")
            with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
                temp = Path(stream.name)
                try:
                    stream.write(text.encode())
                    stream.close()
                    temp.chmod(path.stat().st_mode & 0o777)
                    temp.replace(path)
                finally:
                    temp.unlink(missing_ok=True)
        return sha256(text.encode()).hexdigest()
