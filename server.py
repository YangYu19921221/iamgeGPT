#!/usr/bin/env python3
"""
GPT Image Studio - local server with CORS proxy.

Usage:
    python3 server.py            # listen on 127.0.0.1:8787
    PORT=9000 python3 server.py  # custom port

The browser loads index.html from this server (same origin, no CORS issue),
and any request to /v1/* is forwarded to the upstream specified by the
X-Target-Base request header (e.g. https://pikachu.claudecode.love).
"""

import http.server
import socketserver
import urllib.request
import urllib.error
import os
import sys
import webbrowser
from threading import Timer

PORT = int(os.environ.get('PORT', 8787))
ROOT = os.path.dirname(os.path.abspath(__file__))
TIMEOUT = int(os.environ.get('PROXY_TIMEOUT', 300))

ALLOWED_BASES = {
    'https://pikachu.claudecode.love',
    'https://dk.claudecode.love',
}

# Hop-by-hop or response-shaping headers we should not forward back.
_HOP_BY_HOP = {
    'transfer-encoding', 'content-encoding', 'connection',
    'keep-alive', 'proxy-authenticate', 'proxy-authorization',
    'te', 'trailers', 'upgrade',
}


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=ROOT, **kwargs)

    # ---------- CORS preflight ----------
    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', '*')
        self.send_header('Access-Control-Max-Age', '86400')
        self.end_headers()

    # ---------- Proxy ----------
    def _proxy(self):
        target_base = self.headers.get('X-Target-Base', '').strip().rstrip('/')
        if not target_base:
            self._json_error(400, 'Missing X-Target-Base header')
            return
        if target_base not in ALLOWED_BASES:
            self._json_error(
                403,
                f'Base URL not allowed. Only these are permitted: {sorted(ALLOWED_BASES)}'
            )
            return
        target_url = target_base + self.path

        length = int(self.headers.get('Content-Length', 0) or 0)
        body = self.rfile.read(length) if length else None

        # Forward most headers but drop those that would break the upstream
        # (Host/Origin/Referer should be re-derived; hop-by-hop must go).
        skip = {
            'host', 'origin', 'referer', 'x-target-base',
            'content-length', 'connection', 'keep-alive',
            'proxy-connection', 'upgrade',
        }
        forward_headers = {}
        for key in self.headers.keys():
            if key.lower() in skip:
                continue
            forward_headers[key] = self.headers[key]

        # Use a real browser-ish UA — some gateways reject Python-urllib/*.
        forward_headers.setdefault(
            'User-Agent',
            'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 '
            '(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
        )
        forward_headers.setdefault('Accept', 'application/json, */*;q=0.8')
        forward_headers['Connection'] = 'close'

        last_err = None
        for attempt in range(2):  # one retry on transient disconnect
            req = urllib.request.Request(
                target_url, data=body, method=self.command, headers=forward_headers
            )
            try:
                with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                    self._relay_response(resp.status, resp.getheaders(), resp.read())
                return
            except urllib.error.HTTPError as e:
                try:
                    data = e.read()
                except Exception:
                    data = b''
                self._relay_response(e.code, e.headers.items() if e.headers else [], data)
                return
            except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
                last_err = e
                # only retry on connection drops, not on real network failures
                msg = str(getattr(e, 'reason', e))
                if 'RemoteDisconnected' in msg or 'Connection reset' in msg or 'timed out' in msg.lower():
                    continue
                break
            except Exception as e:
                last_err = e
                break

        reason = getattr(last_err, 'reason', last_err)
        self._json_error(
            502,
            f'Upstream connection failed after retry: {reason!r}. '
            f'目标 {target_url} 关闭了连接 — 可能是 Key 无效 / 请求被风控 / 网关超时。'
        )

    def _relay_response(self, status, headers, body):
        self.send_response(status)
        for k, v in headers:
            if k.lower() in _HOP_BY_HOP:
                continue
            if k.lower() == 'content-length':
                continue
            self.send_header(k, v)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _json_error(self, code, message):
        payload = ('{"error":{"message":%s}}' % _json_str(message)).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(payload)))
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        self.wfile.write(payload)

    # ---------- Routing ----------
    def do_POST(self):
        if self._is_proxy_path():
            self._proxy()
        else:
            self.send_error(404)

    def do_GET(self):
        if self._is_proxy_path():
            self._proxy()
            return
        super().do_GET()

    def _is_proxy_path(self):
        return self.path.startswith('/v1/') or self.path.startswith('/proxy/')

    def log_message(self, fmt, *args):
        sys.stderr.write("[%s] %s\n" % (self.log_date_time_string(), fmt % args))


def _json_str(s):
    import json
    return json.dumps(str(s), ensure_ascii=False)


class ReusableServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def main():
    addr = ('127.0.0.1', PORT)
    try:
        httpd = ReusableServer(addr, Handler)
    except OSError as e:
        print(f'Failed to bind 127.0.0.1:{PORT} -> {e}', file=sys.stderr)
        sys.exit(1)

    url = f'http://127.0.0.1:{PORT}/'
    print('=' * 58)
    print(f' GPT Image Studio is running at: {url}')
    print(' Press Ctrl+C to stop')
    print('=' * 58)
    Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print('\nShutting down...')
        httpd.server_close()


if __name__ == '__main__':
    main()
