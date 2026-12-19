"""Проверка ссылок в итоговой HTML-разметке, включая обычные ссылки Markdown."""

from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = Counter()
        self.urls = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get("id"):
            self.ids[attrs["id"]] += 1
        if tag in {"a", "img"}:
            attr = "href" if tag == "a" else "src"
            if attr in attrs:
                self.urls.add(attrs[attr] or "")


def check_http(url):
    headers = {"User-Agent": "STO-link-checker/1.0"}
    try:
        with urlopen(Request(url, headers=headers, method="HEAD"), timeout=8):
            return
    except HTTPError as exc:
        exc.close()
        if exc.code not in (403, 405, 501):
            raise
    with urlopen(Request(url, headers=headers), timeout=8):
        pass


def validate_links(body, base, check_urls=False):
    links = Links()
    links.feed(body)
    links.close()
    errors = [f"повтор id={key}" for key, n in links.ids.items() if n > 1]
    for url in sorted(links.urls):
        try:
            target = urlsplit(url)
            if not url:
                errors.append("пустая ссылка")
            elif url.startswith("#"):
                if unquote(target.fragment) not in links.ids:
                    errors.append("нет якоря " + url)
            elif target.scheme in ("http", "https") or url.startswith("//"):
                if not target.hostname or any(char.isspace() for char in url):
                    errors.append("некорректный URL " + url)
                elif check_urls:
                    check_http("https:" + url if url.startswith("//") else url)
            elif target.scheme in ("", "file"):
                path = base / Path(unquote(target.path))
                if not path.exists():
                    errors.append("нет файла " + str(path))
        except HTTPError as exc:
            exc.close()
            detail = "доступ ограничен, нужна ручная проверка" if exc.code in (401, 403, 429) else exc.reason
            errors.append(f"{url}: HTTP {exc.code}, {detail}")
        except (ValueError, URLError, OSError) as exc:
            errors.append(f"{url}: {exc}")
    if errors:
        raise ValueError("ошибки ссылок:\n" + "\n".join(errors))
