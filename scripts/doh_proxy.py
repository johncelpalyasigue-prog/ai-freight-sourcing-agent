"""
Local DNS-over-HTTPS aware HTTP CONNECT bridge for Alibaba storefronts.

Problem this solves (measured 2026-12-18):
- The machine resolver returns 122.2.209.58/.65 for *.en.alibaba.com. IPv4 TCP to
  those edge IPs times out and the NAT64 TLS handshake is reset.
- Cloudflare DoH returns live Akamai edges for the same hostnames, and OpenHop
  (127.0.0.1:41987) reaches them with HTTP 200.
- Chromium sends only the hostname in CONNECT to an upstream proxy, so
  --host-resolver-rules cannot redirect it; the proxy must resolve instead.

Behaviour:
- CONNECT for *.en.alibaba.com: resolve A records over DoH, open the upstream
  CONNECT tunnel to the resolved IP, then pipe bytes both ways.
- Every other host: pass the CONNECT target through to OpenHop unchanged.
- Plain HTTP proxy requests: forwarded to OpenHop (storefront hostnames are
  rewritten to the DoH-resolved IP while keeping the original Host header).

Run: backend\\.venv\\Scripts\\python.exe scripts\\doh_proxy.py
Listen: 127.0.0.1:41988 (FREIGHT_DOH_PROXY_PORT)
Upstream: 127.0.0.1:41987 (FREIGHT_OPENHOP_PORT)
"""
from __future__ import annotations

import asyncio
import ipaddress
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from typing import Any

LISTEN_HOST = "127.0.0.1"
LISTEN_PORT = int(os.environ.get("FREIGHT_DOH_PROXY_PORT", "41988"))
UPSTREAM_HOST = "127.0.0.1"
UPSTREAM_PORT = int(os.environ.get("FREIGHT_OPENHOP_PORT", "41987"))
DOH_URLS = (
    "https://cloudflare-dns.com/dns-query",
    "https://dns.google/resolve",
)
DOH_SUFFIXES = (".en.alibaba.com",)
DOH_TIMEOUT_SEC = 6.0
DOH_TTL_MIN_SEC = 10.0
DOH_TTL_MAX_SEC = 300.0
DOH_NEGATIVE_TTL_SEC = 5.0
HEADER_MAX_BYTES = 16384
HEADER_TIMEOUT_SEC = 15.0
UPSTREAM_CONNECT_TIMEOUT_SEC = 25.0
PIPE_CHUNK_BYTES = 65536

_dns_cache: dict[str, tuple[float, list[str]]] = {}
_dns_locks: dict[str, asyncio.Lock] = {}


def _log(message: str) -> None:
    print(f"[DOH-PROXY] {message}", flush=True)


def needs_doh(host: str) -> bool:
    """True for Alibaba storefront hostnames that require DoH edge resolution."""
    normalized = (host or "").strip().lower().rstrip(".")
    if not normalized or normalized == "localhost":
        return False
    try:
        ipaddress.ip_address(normalized)
        return False
    except ValueError:
        pass
    return any(normalized.endswith(suffix) for suffix in DOH_SUFFIXES)


def _parse_doh_a(payload: bytes) -> tuple[list[str], float]:
    data = json.loads(payload.decode("utf-8"))
    ips: list[str] = []
    ttls: list[float] = []
    for answer in data.get("Answer", []) or []:
        if not isinstance(answer, dict):
            continue
        ttl = answer.get("TTL")
        if isinstance(ttl, (int, float)):
            ttls.append(float(ttl))
        if answer.get("type") != 1:
            continue
        value = answer.get("data")
        if not isinstance(value, str):
            continue
        try:
            ipaddress.IPv4Address(value)
        except ValueError:
            continue
        if value not in ips:
            ips.append(value)
    ttl_out = min(ttls) if ttls else 20.0
    return ips, ttl_out


def _doh_request(url: str, host: str, proxy_url: str | None = None) -> bytes:
    query = urllib.parse.urlencode({"name": host, "type": "A"})
    request = urllib.request.Request(
        f"{url}?{query}",
        headers={"accept": "application/dns-json", "user-agent": "freight-doh-proxy/1"},
    )
    if proxy_url:
        proxies: dict[str, str] = {"http": proxy_url, "https": proxy_url}
        opener = urllib.request.build_opener(urllib.request.ProxyHandler(proxies))
    else:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=DOH_TIMEOUT_SEC) as response:
        return response.read(65536)


def _resolve_blocking(host: str) -> tuple[list[str], float]:
    """Query DoH endpoints directly first; fall back to querying through OpenHop."""
    upstream_proxy = f"http://{UPSTREAM_HOST}:{UPSTREAM_PORT}"
    last_error: Exception | None = None
    for via_proxy in (None, upstream_proxy):
        for url in DOH_URLS:
            try:
                payload = _doh_request(url, host, proxy_url=via_proxy)
                ips, ttl = _parse_doh_a(payload)
                if ips:
                    return ips, ttl
                last_error = RuntimeError("DoH returned no A records")
            except Exception as exc:  # noqa: BLE001 - try the next resolver/proxy path
                last_error = exc
    raise RuntimeError(f"DoH resolution failed for {host}: {last_error}")


async def resolve_storefront(host: str) -> list[str]:
    """Resolve a storefront host via cached DoH, deduplicating concurrent lookups."""
    key = host.lower().rstrip(".")
    now = time.monotonic()
    cached = _dns_cache.get(key)
    if cached and cached[0] > now:
        return list(cached[1])
    lock = _dns_locks.setdefault(key, asyncio.Lock())
    async with lock:
        now = time.monotonic()
        cached = _dns_cache.get(key)
        if cached and cached[0] > now:
            return list(cached[1])
        try:
            ips, ttl = await asyncio.to_thread(_resolve_blocking, key)
        except Exception as exc:  # noqa: BLE001 - negative cache and log once per miss
            _dns_cache[key] = (now + DOH_NEGATIVE_TTL_SEC, [])
            _log(f"resolve failed {key}: {exc}")
            return []
        bounded_ttl = max(DOH_TTL_MIN_SEC, min(DOH_TTL_MAX_SEC, ttl))
        _dns_cache[key] = (time.monotonic() + bounded_ttl, ips)
        _log(f"{key} -> {', '.join(ips)} (ttl {int(bounded_ttl)}s)")
        return list(ips)


def _split_target(target: str, default_port: int = 443) -> tuple[str, int]:
    if target.startswith("["):
        close = target.find("]")
        if close == -1:
            raise ValueError("malformed IPv6 target")
        host = target[1:close]
        rest = target[close + 1 :]
        port = int(rest[1:]) if rest.startswith(":") and rest[1:] else default_port
        return host, port
    if target.count(":") == 1:
        host, port_text = target.rsplit(":", 1)
        return host, int(port_text) if port_text else default_port
    return target, default_port


async def _read_header(reader: asyncio.StreamReader) -> bytes:
    data = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=HEADER_TIMEOUT_SEC)
    if len(data) > HEADER_MAX_BYTES:
        raise ValueError("proxy header too large")
    return data


async def _open_upstream_tunnel(dest_host: str, dest_port: int) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    reader, writer = await asyncio.wait_for(
        asyncio.open_connection(UPSTREAM_HOST, UPSTREAM_PORT, limit=HEADER_MAX_BYTES),
        timeout=UPSTREAM_CONNECT_TIMEOUT_SEC,
    )
    request = (
        f"CONNECT {dest_host}:{dest_port} HTTP/1.1\r\n"
        f"Host: {dest_host}:{dest_port}\r\n"
        "Proxy-Connection: keep-alive\r\n\r\n"
    )
    try:
        writer.write(request.encode("ascii"))
        await writer.drain()
        response = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=UPSTREAM_CONNECT_TIMEOUT_SEC)
    except Exception:
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        raise
    status_line = response.split(b"\r\n", 1)[0].decode("latin1", "replace")
    parts = status_line.split()
    if len(parts) < 2 or parts[1] != "200":
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        raise RuntimeError(f"upstream CONNECT rejected: {status_line}")
    return reader, writer


async def _pipe_bidirectional(
    client_reader: asyncio.StreamReader,
    client_writer: asyncio.StreamWriter,
    upstream_reader: asyncio.StreamReader,
    upstream_writer: asyncio.StreamWriter,
) -> None:
    async def pump(source: asyncio.StreamReader, sink: asyncio.StreamWriter) -> None:
        try:
            while True:
                chunk = await source.read(PIPE_CHUNK_BYTES)
                if not chunk:
                    break
                sink.write(chunk)
                await sink.drain()
        except Exception:
            pass
        finally:
            try:
                if not sink.is_closing():
                    sink.write_eof()
            except Exception:
                pass

    client_to_upstream = asyncio.create_task(pump(client_reader, upstream_writer))
    upstream_to_client = asyncio.create_task(pump(upstream_reader, client_writer))
    try:
        await asyncio.wait({client_to_upstream, upstream_to_client}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in (client_to_upstream, upstream_to_client):
            task.cancel()
        await asyncio.gather(client_to_upstream, upstream_to_client, return_exceptions=True)


async def _send_status(writer: asyncio.StreamWriter, status: str) -> None:
    body = f"{status}\r\n".encode("ascii", "replace")
    try:
        writer.write(
            f"HTTP/1.1 {status}\r\nContent-Type: text/plain\r\nContent-Length: {len(body)}"
            "\r\nConnection: close\r\n\r\n".encode("ascii")
            + body
        )
        await writer.drain()
    except Exception:
        pass


async def _handle_connect(
    host: str,
    port: int,
    client_reader: asyncio.StreamReader,
    client_writer: asyncio.StreamWriter,
) -> None:
    targets: list[str]
    if needs_doh(host):
        ips = await resolve_storefront(host)
        if not ips:
            await _send_status(client_writer, "502 Bad Gateway")
            return
        targets = ips[:4]
    else:
        targets = [host]

    last_error: Exception | None = None
    for target in targets:
        try:
            upstream_reader, upstream_writer = await _open_upstream_tunnel(target, port)
        except Exception as exc:  # noqa: BLE001 - try the next resolved edge
            last_error = exc
            continue
        try:
            client_writer.write(
                b"HTTP/1.1 200 Connection Established\r\nProxy-Agent: freight-doh-proxy\r\n\r\n"
            )
            await client_writer.drain()
            await _pipe_bidirectional(client_reader, client_writer, upstream_reader, upstream_writer)
        finally:
            try:
                upstream_writer.close()
                await upstream_writer.wait_closed()
            except Exception:
                pass
        return

    _log(f"CONNECT failed {host}:{port}: {last_error}")
    await _send_status(client_writer, "502 Bad Gateway")


def _rewrite_plain_request(header: bytes, ip: str) -> bytes:
    """Rewrite an absolute-URI plain HTTP request target to the resolved IP."""
    lines = header[:-4].split(b"\r\n")
    if not lines:
        return header
    parts = lines[0].split(b" ")
    if len(parts) < 3:
        return header
    parsed = urllib.parse.urlsplit(parts[1].decode("latin1"))
    new_target = f"http://{ip}{parsed.path or '/'}"
    if parsed.query:
        new_target += f"?{parsed.query}"
    lines[0] = b" ".join((parts[0], new_target.encode("ascii", "replace"), parts[2]))
    return b"\r\n".join(lines) + b"\r\n\r\n"


async def _handle_plain(
    header: bytes,
    client_reader: asyncio.StreamReader,
    client_writer: asyncio.StreamWriter,
) -> None:
    # Optional health probe used by tests/launchers: GET /__health
    first_line = header.split(b"\r\n", 1)[0].decode("latin1", "replace")
    first_parts = first_line.split()
    if len(first_parts) >= 2 and first_parts[0].upper() == "GET":
        target = first_parts[1]
        if target in ("/__health", f"http://{LISTEN_HOST}:{LISTEN_PORT}/__health"):
            body = json.dumps(
                {"ok": True, "upstream": f"{UPSTREAM_HOST}:{UPSTREAM_PORT}", "suffixes": list(DOH_SUFFIXES)}
            ).encode("utf-8")
            client_writer.write(
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: "
                + str(len(body)).encode("ascii")
                + b"\r\nConnection: close\r\n\r\n"
                + body
            )
            await client_writer.drain()
            return

    outgoing_header = header
    if len(first_parts) >= 2 and first_parts[0].upper() not in ("CONNECT",):
        parsed = urllib.parse.urlsplit(first_parts[1])
        host = parsed.hostname or ""
        if parsed.scheme == "http" and needs_doh(host):
            ips = await resolve_storefront(host)
            if not ips:
                await _send_status(client_writer, "502 Bad Gateway")
                return
            outgoing_header = _rewrite_plain_request(header, ips[0])

    upstream_reader, upstream_writer = await _open_raw_upstream()
    try:
        upstream_writer.write(outgoing_header)
        await upstream_writer.drain()
        await _pipe_bidirectional(client_reader, client_writer, upstream_reader, upstream_writer)
    finally:
        try:
            upstream_writer.close()
            await upstream_writer.wait_closed()
        except Exception:
            pass


async def _open_raw_upstream() -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    """Open a plain HTTP-proxy connection to OpenHop (no CONNECT preamble)."""
    return await asyncio.wait_for(
        asyncio.open_connection(UPSTREAM_HOST, UPSTREAM_PORT, limit=HEADER_MAX_BYTES),
        timeout=UPSTREAM_CONNECT_TIMEOUT_SEC,
    )


async def handle_client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        header = await _read_header(reader)
    except Exception:
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        return
    try:
        first_line = header.split(b"\r\n", 1)[0].decode("latin1", "replace")
        parts = first_line.split()
        if len(parts) < 3:
            await _send_status(writer, "400 Bad Request")
            return
        method, target = parts[0].upper(), parts[1]
        if method == "CONNECT":
            try:
                host, port = _split_target(target)
            except ValueError:
                await _send_status(writer, "400 Bad Request")
                return
            await _handle_connect(host, port, reader, writer)
        else:
            await _handle_plain(header, reader, writer)
    except Exception as exc:  # noqa: BLE001 - never let one client kill the server
        _log(f"client error: {exc}")
        await _send_status(writer, "502 Bad Gateway")
    finally:
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass


async def main() -> int:
    try:
        server = await asyncio.start_server(handle_client, LISTEN_HOST, LISTEN_PORT, limit=HEADER_MAX_BYTES)
    except OSError as exc:
        _log(f"cannot listen on {LISTEN_HOST}:{LISTEN_PORT}: {exc}")
        return 1
    _log(
        f"listening {LISTEN_HOST}:{LISTEN_PORT} -> upstream {UPSTREAM_HOST}:{UPSTREAM_PORT}; "
        f"DoH suffixes {', '.join(DOH_SUFFIXES)}"
    )
    async with server:
        await server.serve_forever()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(main()))
    except KeyboardInterrupt:
        raise SystemExit(0)
