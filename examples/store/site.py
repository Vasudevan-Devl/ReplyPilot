"""Serve just the example storefront, never the project directory."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from uuid import UUID


def server(snippet=None):
    class Store(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlsplit(self.path)
            if url.path == "/favicon.ico":
                self.send_response(204)
                self.end_headers()
                return
            if url.path != "/":
                return self.send_error(404)
            embed = snippet
            if not embed and not url.query:
                embed = ('<aside style="padding:20px;text-align:center;background:#173e39;color:white">'
                    'Local storefront preview · '
                    '<a style="color:white" href="http://127.0.0.1:8000/#website">Connect your website widget</a>'
                    ' and select Open test store to chat.</aside>')
            if not embed:
                try:
                    bot = UUID(parse_qs(url.query)["bot"][0])
                except (ValueError, KeyError):
                    return self.send_error(400, "Supply a valid bot ID using ?bot=")
                embed = f'<script src="http://127.0.0.1:8000/widget.js" data-bot-id="{bot}" async></script>'
            html = (
                Path(__file__)
                .with_name("index.html")
                .read_text(encoding="utf8")
                .replace("<!-- REPLYPILOT -->", embed)
                .encode()
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)

    return ThreadingHTTPServer(("127.0.0.1", 8126), Store)


if __name__ == "__main__":
    with server() as app:
        app.serve_forever()
