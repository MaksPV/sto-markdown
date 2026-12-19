"""Project-level MCP configuration, preserving unrelated settings and comments."""
import json
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile

import json5
import tomlkit

SERVER = str(Path(__file__).with_name("editor_mcp.py").resolve())
CLIENTS = {
    "OpenCode": ("opencode.json", ("mcp", "servers")),
    "Codex": (".codex/config.toml", ("mcp_servers",)),
    "Claude Code": (".mcp.json", ("mcpServers",)),
    "Cursor": (".cursor/mcp.json", ("mcpServers",)),
    "Gemini CLI": (".gemini/settings.json", ("mcpServers",)),
}
NAME = "sto"


def config_path(root, client):
    path = root / CLIENTS[client][0]
    if client == "OpenCode" and path.with_suffix(".jsonc").exists():
        path = path.with_suffix(".jsonc")
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("Настройки по символической ссылке не изменяются")
    return path


def entry(client, document):
    args = [SERVER, str(document), "--client", client]
    if client == "OpenCode":
        return {"type": "local", "command": [sys.executable, *args]}
    return {"command": sys.executable, "args": args}


def parse(path, text):
    if path.suffix == ".toml":
        return tomlkit.parse(text)
    return json5.loads(text, allow_duplicate_keys=False)


def skip(text, pos):
    return re.compile(r"(?:\s+|//[^\n]*|/\*.*?\*/)*", re.S).match(text, pos).end()


def patch_json(text, keys, value, start=0):
    """Splice only the requested member of a validated JSON/JSONC object."""
    opening = skip(text, start)
    if text[opening] != "{":
        raise ValueError("Ожидается объект JSON")
    pos = skip(text, opening + 1)
    previous = None
    while text[pos] != "}":
        if text[pos] != '"':
            raise ValueError("Для ключей JSON используйте двойные кавычки")
        name, end = json.JSONDecoder().raw_decode(text, pos)
        begin = skip(text, skip(text, end) + 1)
        if name == keys[0] and len(keys) > 1:
            return patch_json(text, keys[1:], value, begin)
        _, error, end = json5.parse(text, start=begin, consume_trailing=False)
        if error:
            raise ValueError("Не удалось разобрать настройки JSON")
        comma = skip(text, end)
        if name == keys[0]:
            if value is not None:
                return text[:begin] + json.dumps(value, ensure_ascii=False) + text[end:]
            if text[comma] == ",":
                return text[:pos] + text[comma + 1:]
            return text[:previous if previous is not None else pos] + text[end:]
        if text[comma] != ",":
            break
        previous = comma
        pos = skip(text, comma + 1)
    if value is None:
        return text
    for key in reversed(keys):
        value = {key: value}
    member = json.dumps(value, ensure_ascii=False, indent=2)[1:-1]
    separator = "" if text[skip(text, opening + 1)] == "}" else ","
    return text[:opening + 1] + member.rstrip() + separator + "\n" + text[opening + 1:]


def settings(document, client, legacy=False):
    path = config_path(document.parent, client)
    raw = path.read_bytes() if path.exists() else None
    text = raw.decode("utf-8") if raw is not None else ("" if client == "Codex" else "{}")
    data = parse(path, text)
    keys = CLIENTS[client][1]
    if client == "OpenCode" and legacy:
        keys = ("mcp",)
    group = data
    for key in keys:
        if not isinstance(group, dict):
            raise ValueError(f"Ожидается объект {key}")
        group = group.get(key, {})
    if not isinstance(group, dict):
        raise ValueError("Ожидается список серверов в виде объекта")
    existing = group.get(NAME)
    if NAME in group:
        if not isinstance(existing, dict):
            raise ValueError("Имя sto занято")
        args = existing.get("args")
        if client == "OpenCode":
            command = existing.get("command")
            args = command[1:] if isinstance(command, list) else None
        if not isinstance(args, list) or not args or args[0] != SERVER:
            raise ValueError("Имя sto занято другим сервером")
    return path, raw, text, data, keys, existing


def configure(document, client, legacy=False, remove=False):
    path, raw, text, data, keys, existing = settings(document, client, legacy)
    value = None if remove else entry(client, document)
    if value == existing:
        return
    if existing is not None and not remove:
        value = {**existing, **value}
    group = data
    for key in keys:
        if key not in group:
            group[key] = {}
        group = group[key]
    if remove:
        del group[NAME]
        if client == "Codex" and not group and "mcp_servers" not in tomlkit.parse(tomlkit.dumps(data)):
            del data["mcp_servers"]
    else:
        group[NAME] = value
    updated = (tomlkit.dumps(data) if client == "Codex" else
               patch_json(text, (*keys, NAME), value))
    if parse(path, updated) != data:
        raise ValueError("Проверка настроек после изменения не пройдена")
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(updated.encode())
            stream.close()
            if (path.read_bytes() if path.exists() else None) != raw:
                raise ValueError("Настройки изменились, повторите операцию")
            if raw is not None:
                temp.chmod(path.stat().st_mode & 0o777)
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
