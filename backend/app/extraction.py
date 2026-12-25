import csv, io, zipfile, socket, ipaddress
from urllib.parse import urlsplit, urljoin, urldefrag
from urllib.robotparser import RobotFileParser
import httpx
from bs4 import BeautifulSoup


def clean(text):
    value = "\n".join(
        " ".join(line.split()) for line in text.splitlines() if line.strip()
    )
    if not value or len(value) > 400000 or "\0" in value:
        raise ValueError("Invalid text")
    return value


def extract(filename, data):
    kind = filename.rsplit(".", 1)[-1].lower()
    if not 0 < len(data) <= 5 * 1024 * 1024:
        raise ValueError()
    if kind == "pdf" and data.startswith(b"%PDF-"):
        import pymupdf

        with pymupdf.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass or len(doc) > 150:
                raise ValueError()
            return clean("\n".join(p.get_text() for p in doc))
    if kind == "docx" and data.startswith(b"PK"):
        from docx import Document

        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if (
                len(z.infolist()) > 500
                or sum(i.file_size for i in z.infolist()) > 20000000
                or "word/document.xml" not in z.namelist()
            ):
                raise ValueError()
        doc = Document(io.BytesIO(data))
        return clean(
            "\n".join(
                [p.text for p in doc.paragraphs]
                + [
                    " | ".join(c.text for c in row.cells)
                    for t in doc.tables
                    for row in t.rows
                ]
            )
        )
    if kind in ("txt", "csv"):
        text = data.decode("utf-8-sig")
        if any(ord(ch) < 32 and ch not in "\n\r\t" for ch in text):
            raise ValueError()
        if kind == "csv":
            text = "\n".join(
                " | ".join(r) for r in csv.reader(io.StringIO(text), strict=True)
            )
        return clean(text)
    raise ValueError()


def chunks(text):
    while text:
        end = len(text)
        if end > 1400:
            end = max(text.rfind("\n", 750, 1400), text.rfind(" ", 750, 1400))
            if end < 0:
                end = 1400
        yield text[:end]
        text = text[end:].lstrip()


def validate(url):
    u = urlsplit(url)
    if (
        u.scheme != "https"
        or u.port not in (None, 443)
        or not u.hostname
        or u.username is not None
        or "\\" in url
        or "%" in u.netloc
        or u.query
    ):
        raise ValueError()
    addresses = [
        ipaddress.ip_address(r[4][0])
        for r in socket.getaddrinfo(u.hostname, 443, type=socket.SOCK_STREAM)
    ]
    if not addresses or any(
        not a.is_global
        or a.is_multicast
        or a.is_reserved
        or getattr(a, "ipv4_mapped", None)
        for a in addresses
    ):
        raise ValueError()
    return u.hostname, str(sorted(addresses, key=lambda x: x.version)[0])


def fetch(url, robots=False):
    host, ip = validate(url)
    pinned = httpx.URL(url).copy_with(host=ip)
    with httpx.Client(timeout=7, trust_env=False, follow_redirects=False) as client:
        with client.stream(
            "GET",
            pinned,
            headers={
                "host": host,
                "User-Agent": "ReplyPilot",
                "Accept-Encoding": "identity",
            },
            extensions={"sni_hostname": host},
        ) as response:
            if robots and response.status_code == 404:
                return ""
            response.raise_for_status()
            if not robots and "text/html" not in response.headers.get(
                "content-type", ""
            ):
                raise ValueError()
            if response.headers.get("content-encoding", "identity") != "identity":
                raise ValueError()
            buf = bytearray()
            for block in response.iter_raw():
                buf.extend(block)
                if len(buf) > 2000000:
                    raise ValueError()
            return buf.decode("utf-8", errors="replace")


def crawl(url):
    rules = RobotFileParser()
    rules.parse(fetch(urljoin(url, "/robots.txt"), True).splitlines())
    queue = [url]
    texts = []
    for link in queue:
        if not rules.can_fetch("ReplyPilot", link):
            continue
        try:
            html = fetch(link)
        except (httpx.HTTPError, ValueError):
            if link == url:
                raise
            continue
        soup = BeautifulSoup(html, "html.parser")
        if soup.find("input", type="password"):
            continue
        for tag in soup.select("script,style,form,noscript,svg"):
            tag.decompose()
        texts.append(link + "\n" + soup.get_text(" ", strip=True))
        if rules.crawl_delay("ReplyPilot") or rules.request_rate("ReplyPilot"):
            break
        for a in soup.select("a[href]"):
            if len(queue) >= 3:
                break
            target = urldefrag(urljoin(link, a["href"]))[0]
            if (
                urlsplit(target).netloc == urlsplit(url).netloc
                and target.startswith("https://")
                and "?" not in target
                and target not in queue
                and rules.can_fetch("ReplyPilot", target)
            ):
                queue.append(target)
    return clean("\n".join(texts))
