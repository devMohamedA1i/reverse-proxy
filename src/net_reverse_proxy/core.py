"""Lightweight async HTTP reverse proxy (stdlib asyncio only)."""

from __future__ import annotations

import asyncio

HOP_BY_HOP = {
    "connection",
    "keep-alive",
    "proxy-connection",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
}


class RouteTable:
    def __init__(self, routes):
        """routes: [{prefix: '/api', upstream: 'host:port'}]"""
        self.routes = []
        for route in routes or []:
            host, _, port = str(route["upstream"]).partition(":")
            self.routes.append(
                {
                    "prefix": str(route.get("prefix", "/")),
                    "host": host,
                    "port": int(port or 80),
                    "strip_prefix": bool(route.get("strip_prefix", False)),
                }
            )
        self.routes.sort(key=lambda r: -len(r["prefix"]))

    def match(self, path):
        for route in self.routes:
            if path.startswith(route["prefix"]):
                return route
        return None

    def rewrite_path(self, route, path):
        if route["strip_prefix"]:
            stripped = path[len(route["prefix"]) :]
            return "/" + stripped.lstrip("/") if stripped else "/"
        return path


def rewrite_headers(headers, upstream_host, client_ip):
    out = []
    forwarded_for = None
    for name, value in headers:
        lowered = name.lower()
        if lowered in HOP_BY_HOP or lowered == "host":
            continue
        if lowered == "x-forwarded-for":
            forwarded_for = value
            continue
        out.append((name, value))
    out.append(("Host", upstream_host))
    chain = f"{forwarded_for}, {client_ip}" if forwarded_for else client_ip
    out.append(("X-Forwarded-For", chain))
    out.append(("X-Forwarded-Proto", "http"))
    return out


async def tcp_health(host, port, timeout=1.0):
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port), timeout=timeout
        )
        writer.close()
        await writer.wait_closed()
        return True
    except OSError:
        return False


class ReverseProxy:
    def __init__(self, routes, health_timeout=1.0):
        self.table = RouteTable(routes)
        self.health_timeout = health_timeout
        self.health = {}

    async def check_health(self):
        results = {}
        for route in self.table.routes:
            key = f"{route['host']}:{route['port']}"
            results[key] = await tcp_health(
                route["host"], route["port"], timeout=self.health_timeout
            )
        self.health = results
        return results

    async def handle_client(self, reader, writer):
        try:
            header_blob = b""
            while b"\r\n\r\n" not in header_blob:
                chunk = await reader.read(4096)
                if not chunk:
                    return
                header_blob += chunk
            head, _, rest = header_blob.partition(b"\r\n\r\n")
            lines = head.decode("iso-8859-1").split("\r\n")
            method, target, version = lines[0].split(" ", 2)
            headers = []
            for line in lines[1:]:
                name, _, value = line.partition(":")
                headers.append((name.strip(), value.strip()))
            header_map = {k.lower(): v for k, v in headers}
            body = rest
            length = int(header_map.get("content-length", 0) or 0)
            while len(body) < length:
                chunk = await reader.read(4096)
                if not chunk:
                    break
                body += chunk
            body = body[:length]
            path = target.split("?", 1)[0]
            route = self.table.match(path)
            peer = writer.get_extra_info("peername")
            client_ip = peer[0] if peer else "127.0.0.1"
            if route is None:
                writer.write(b"HTTP/1.1 404 Not Found\r\nContent-Length: 9\r\n\r\nnot found")
                await writer.drain()
                return
            key = f"{route['host']}:{route['port']}"
            if key in self.health and not self.health[key]:
                writer.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 11\r\n\r\nbad gateway")
                await writer.drain()
                return
            rewritten = rewrite_headers(headers, key, client_ip)
            upstream_path = self.table.rewrite_path(route, target)
            request_lines = [f"{method} {upstream_path} {version}"]
            request_lines += [f"{k}: {v}" for k, v in rewritten]
            request_lines.append(f"Content-Length: {len(body)}")
            upstream_reader, upstream_writer = await asyncio.open_connection(
                route["host"], route["port"]
            )
            try:
                upstream_writer.write(("\r\n".join(request_lines) + "\r\n\r\n").encode() + body)
                await upstream_writer.drain()
                while True:
                    data = await upstream_reader.read(65536)
                    if not data:
                        break
                    writer.write(data)
                    await writer.drain()
            finally:
                upstream_writer.close()
        except (OSError, ValueError):
            try:
                writer.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 11\r\n\r\nbad gateway")
                await writer.drain()
            except OSError:
                pass
        finally:
            writer.close()

    async def start(self, host="127.0.0.1", port=0):
        server = await asyncio.start_server(self.handle_client, host, port)
        await server.start_serving()
        return server
