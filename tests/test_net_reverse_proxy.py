import asyncio

from net_reverse_proxy import ReverseProxy, RouteTable, rewrite_headers
from net_reverse_proxy.cli import main


def test_routing_and_rewrite():
    table = RouteTable(
        [
            {"prefix": "/", "upstream": "127.0.0.1:9001"},
            {"prefix": "/api", "upstream": "127.0.0.1:9002", "strip_prefix": True},
        ]
    )
    assert table.match("/api/users")["port"] == 9002
    assert table.rewrite_path(table.match("/api/users"), "/api/users") == "/users"
    headers = rewrite_headers(
        [("Host", "me"), ("Connection", "keep-alive"), ("X-Custom", "1")],
        "127.0.0.1:9002",
        "10.0.0.9",
    )
    names = {k.lower() for k, _ in headers}
    assert "connection" not in names and "host" in names
    assert ("X-Forwarded-For", "10.0.0.9") in headers


def test_end_to_end_proxy():
    async def scenario():
        seen = {}

        async def upstream(reader, writer):
            data = b""
            while b"\r\n\r\n" not in data:
                chunk = await reader.read(4096)
                if not chunk:
                    writer.close()
                    return
                data += chunk
            seen["head"] = data.decode("iso-8859-1")
            writer.write(
                b"HTTP/1.1 200 OK\r\nContent-Length: 12\r\nConnection: close\r\n\r\nupstream-ok!"
            )
            await writer.drain()
            writer.close()

        upstream_server = await asyncio.start_server(upstream, "127.0.0.1", 0)
        upstream_port = upstream_server.sockets[0].getsockname()[1]
        proxy = ReverseProxy([{"prefix": "/", "upstream": f"127.0.0.1:{upstream_port}"}])
        proxy_server = await proxy.start("127.0.0.1", 0)
        proxy_port = proxy_server.sockets[0].getsockname()[1]
        try:
            await proxy.check_health()
            reader, writer = await asyncio.open_connection("127.0.0.1", proxy_port)
            writer.write(b"GET /hello HTTP/1.1\r\nHost: example.test\r\n\r\n")
            await writer.drain()
            response = b""
            while True:
                chunk = await reader.read(4096)
                if not chunk:
                    break
                response += chunk
            writer.close()
            return response, seen
        finally:
            proxy_server.close()
            upstream_server.close()
            await proxy_server.wait_closed()
            await upstream_server.wait_closed()

    response, seen = asyncio.run(scenario())
    assert b"upstream-ok!" in response
    assert "x-forwarded-for" in seen["head"].lower()


def test_cli(capsys):
    assert main(["--json"]) == 0
    assert '"routes"' in capsys.readouterr().out
