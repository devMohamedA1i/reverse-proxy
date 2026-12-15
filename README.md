# net-reverse-proxy

Lightweight async HTTP reverse proxy (stdlib asyncio) with longest-prefix routing, header rewriting, and TCP health checks. Written in Python for networking, protocols, proxies, and parsers, it runs locally and its test suite is fully testable offline.

## Problem

A tiny correct proxy beats a framework dependency for edge routing demos. This one longest-prefix routes, rewrites Host/X-Forwarded-*, strips hop-by-hop headers, and gates dead upstreams with 502s.

## Quickstart

1. Install:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

2. Check upstream health from routes JSON:

```bash
net-reverse-proxy --routes routes.json --check-health --json
```

3. Demo config summary:

```bash
net-reverse-proxy --json
```

## Architecture

Routes are `{prefix, upstream[, strip_prefix]}` sorted by prefix length. The asyncio server parses requests (Content-Length bodies), forwards to the matched upstream, and streams the response back. `check_health` TCP-probes every upstream and caches results for 502 gating.

## Usage

```python
from net_reverse_proxy import ReverseProxy

proxy = ReverseProxy([{"prefix": "/api", "upstream": "127.0.0.1:9000"}])
await proxy.start(port=8080)
```

CLI flags: `--routes PATH`, `--check-health`, and `--json`.

## License

Apache-2.0. See [LICENSE](LICENSE).
