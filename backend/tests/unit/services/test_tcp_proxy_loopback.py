"""Drucker-Proxy über echte Verbindungen auf dem eigenen Rechner (tcp_proxy).

Der Proxy steht zwischen Slicer und Drucker. Hier spielt ein kleiner Server den Drucker, der Test den Slicer:
so wird geprüft, was wirklich über die Leitung geht, nicht nur welche Methode gerufen wurde.
"""

import asyncio
import re
import ssl

import pytest

from backend.app.services.virtual_printer.certificate import CertificateService
from backend.app.services.virtual_printer.tcp_proxy import FTPTLSProxy, TCPProxy, TLSProxy

pytestmark = pytest.mark.asyncio
LOCAL = "127.0.0.1"


def _port(server) -> int:
    return server.sockets[0].getsockname()[1]


async def _until(check, timeout: float = 5.0):
    async def poll():
        while not check():
            await asyncio.sleep(0.01)

    await asyncio.wait_for(poll(), timeout)


async def _run(proxy):
    task = asyncio.create_task(proxy.start())
    await _until(lambda: proxy._server is not None and proxy._server.sockets)
    return task, _port(proxy._server)


async def _end(proxy, task):
    await proxy.stop()
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


@pytest.fixture
def certs(tmp_path):
    return CertificateService(cert_dir=tmp_path, serial="01P00A391800001").ensure_certificates()


@pytest.fixture
def server_tls(certs):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(*certs)
    return ctx


@pytest.fixture
def client_tls():
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


async def _echo(reader, writer):
    while data := await reader.read(1024):
        writer.write(b"echo:" + data)
        await writer.drain()
    writer.close()


class TestTCPProxy:
    async def test_carries_both_directions_and_reports_the_client(self):
        seen = []
        printer = await asyncio.start_server(_echo, LOCAL, 0)
        proxy = TCPProxy(
            "Bind",
            0,
            LOCAL,
            _port(printer),
            bind_address=LOCAL,
            on_connect=lambda c: seen.append(("auf", c)),
            on_disconnect=lambda c: seen.append(("zu", c)),
        )
        task, port = await _run(proxy)
        try:
            reader, writer = await asyncio.open_connection(LOCAL, port)
            client = "{}:{}".format(*writer.get_extra_info("sockname"))
            writer.write(b"hallo")
            assert await asyncio.wait_for(reader.readexactly(10), 5) == b"echo:hallo"
            writer.close()
            await _until(lambda: len(seen) == 2)
            assert seen == [("auf", client), ("zu", client)]
            assert proxy._active_connections == {}
        finally:
            await _end(proxy, task)
            printer.close()

    async def test_closes_the_client_when_the_printer_is_unreachable(self):
        gone = await asyncio.start_server(_echo, LOCAL, 0)
        dead_port = _port(gone)
        gone.close()
        await gone.wait_closed()
        proxy = TCPProxy("Bind", 0, LOCAL, dead_port, bind_address=LOCAL)
        task, port = await _run(proxy)
        try:
            reader, writer = await asyncio.open_connection(LOCAL, port)
            assert await asyncio.wait_for(reader.read(), 10) == b""
            writer.close()
        finally:
            await _end(proxy, task)

    async def test_a_failing_callback_does_not_cost_the_connection(self):
        def broken(_client):
            raise RuntimeError("Anzeige kaputt")

        printer = await asyncio.start_server(_echo, LOCAL, 0)
        proxy = TCPProxy("Bind", 0, LOCAL, _port(printer), bind_address=LOCAL, on_connect=broken, on_disconnect=broken)
        task, port = await _run(proxy)
        try:
            reader, writer = await asyncio.open_connection(LOCAL, port)
            writer.write(b"x")
            assert await asyncio.wait_for(reader.readexactly(6), 5) == b"echo:x"
            writer.close()
        finally:
            await _end(proxy, task)
            printer.close()

    async def test_stop_disconnects_an_open_client(self):
        ended = []
        printer = await asyncio.start_server(_echo, LOCAL, 0)
        proxy = TCPProxy("Bind", 0, LOCAL, _port(printer), bind_address=LOCAL, on_disconnect=ended.append)
        task, port = await _run(proxy)
        reader, writer = await asyncio.open_connection(LOCAL, port)
        await _until(lambda: proxy._active_connections)
        await _end(proxy, task)
        assert await asyncio.wait_for(reader.read(), 5) == b""
        assert ended and proxy._server is None
        writer.close()
        printer.close()


class TestTLSProxy:
    async def test_encrypts_both_sides_and_hides_the_printer_address(self, certs, server_tls, client_tls):
        """Der Slicer darf die echte Druckeradresse nicht sehen, sonst umgeht er den Proxy."""
        got = asyncio.Queue()

        async def mqtt_printer(reader, writer):
            await got.put(await reader.readexactly(4))
            body = b"\x00\x01t" + b'{"ip":"192.168.1.100"}'
            writer.write(bytes([0x30, len(body)]) + body)
            await writer.drain()
            await reader.read()
            writer.close()

        printer = await asyncio.start_server(mqtt_printer, LOCAL, 0, ssl=server_tls)
        proxy = TLSProxy(
            "MQTT", 0, LOCAL, _port(printer), *certs, bind_address=LOCAL, rewrite_ip=("192.168.1.100", "10.0.0.1")
        )
        task, port = await _run(proxy)
        try:
            reader, writer = await asyncio.open_connection(LOCAL, port, ssl=client_tls)
            writer.write(b"ping")
            head = await asyncio.wait_for(reader.readexactly(2), 5)
            body = await asyncio.wait_for(reader.readexactly(head[1]), 5)
            assert await got.get() == b"ping"
            assert body == b"\x00\x01t" + b'{"ip":"10.0.0.1"}'
            writer.close()
        finally:
            await _end(proxy, task)
            printer.close()

    async def test_closes_the_client_when_the_printer_speaks_no_tls(self, certs, client_tls):
        async def plain(reader, writer):
            await reader.read(10)
            writer.write(b"kein TLS\r\n")
            await writer.drain()
            writer.close()

        printer = await asyncio.start_server(plain, LOCAL, 0)
        proxy = TLSProxy("MQTT", 0, LOCAL, _port(printer), *certs, bind_address=LOCAL)
        task, port = await _run(proxy)
        try:
            reader, writer = await asyncio.open_connection(LOCAL, port, ssl=client_tls)
            assert await asyncio.wait_for(reader.read(), 10) == b""
            writer.close()
        finally:
            await _end(proxy, task)
            printer.close()


class _FtpPrinter:
    """Druckerseite: Steuerkanal mit TLS, Datenkanal im Klartext (PROT C)."""

    def __init__(self, download: bytes = b"", extended: bool = False):
        self.download, self.extended = download, extended
        self.commands, self.uploads = [], []

    async def start(self, tls):
        self.data = await asyncio.start_server(self._data, "0.0.0.0", 0)  # nosec B104
        self.control = await asyncio.start_server(self._control, LOCAL, 0, ssl=tls)

    async def _control(self, reader, writer):
        writer.write(b"220 bereit\r\n")
        while line := await reader.readline():
            self.commands.append(line.strip())
            port = _port(self.data)
            if line.strip() == b"PASV":
                reply = f"227 Entering Passive Mode (127,0,0,1,{port // 256},{port % 256})"
            elif line.strip() == b"EPSV":
                reply = f"229 Entering Extended Passive Mode (|||{port}|)"
            else:
                reply = "200 ok"
            writer.write(reply.encode() + b"\r\n")
            await writer.drain()
        writer.close()

    async def _data(self, reader, writer):
        if self.download:
            writer.write(self.download)
            await writer.drain()
        else:
            self.uploads.append(await reader.read())
        writer.close()

    def close(self):
        self.data.close()
        self.control.close()


@pytest.fixture
async def ftp(certs, server_tls, client_tls):
    opened = []

    async def build(**kwargs):
        printer = _FtpPrinter(**kwargs)
        await printer.start(server_tls)
        proxy = FTPTLSProxy("FTP", 0, LOCAL, _port(printer.control), *certs, bind_address=LOCAL)
        task, port = await _run(proxy)
        reader, writer = await asyncio.open_connection(LOCAL, port, ssl=client_tls)
        opened.append((printer, proxy, task, writer))
        assert await asyncio.wait_for(reader.readline(), 5) == b"220 bereit\r\n"

        async def ask(command: bytes) -> str:
            writer.write(command + b"\r\n")
            return (await asyncio.wait_for(reader.readline(), 5)).decode()

        return printer, proxy, ask

    yield build
    for printer, proxy, task, writer in opened:
        writer.close()
        await _end(proxy, task)
        printer.close()


def _pasv_port(reply: str) -> int:
    high, low = re.search(r"\(127,0,0,1,(\d+),(\d+)\)", reply).groups()
    return int(high) * 256 + int(low)


class TestFTPProxy:
    async def test_upload_reaches_the_printer_through_a_local_port(self, ftp):
        printer, _proxy, ask = await ftp()
        assert (await ask(b"USER bblp")).startswith("200")
        port = _pasv_port(await ask(b"PASV"))
        assert port != _port(printer.data), "der Slicer wäre am Proxy vorbei direkt beim Drucker gelandet"
        _reader, writer = await asyncio.open_connection(LOCAL, port)
        writer.write(b"G1 X10\n" * 5000)
        await writer.drain()
        await _until(lambda: printer.uploads)
        assert printer.uploads == [b"G1 X10\n" * 5000]
        assert printer.commands == [b"USER bblp", b"PASV"]
        writer.close()

    async def test_download_comes_back_to_the_slicer(self, ftp):
        printer, _proxy, ask = await ftp(download=b"liste" * 100)
        reader, writer = await asyncio.open_connection(LOCAL, _pasv_port(await ask(b"PASV")))
        assert await asyncio.wait_for(reader.read(), 10) == b"liste" * 100
        writer.close()

    async def test_extended_passive_reply_is_rewritten_too(self, ftp):
        printer, _proxy, ask = await ftp()
        reply = await ask(b"EPSV")
        port = int(re.search(r"\(\|\|\|(\d+)\|\)", reply).group(1))
        assert reply.startswith("229 ") and port != _port(printer.data)

    async def test_an_empty_file_still_ends_the_upload(self, ftp):
        printer, _proxy, ask = await ftp()
        _reader, writer = await asyncio.open_connection(LOCAL, _pasv_port(await ask(b"PASV")))
        writer.close()
        await _until(lambda: printer.uploads)
        assert printer.uploads == [b""]

    async def test_a_stranger_cannot_use_the_data_port(self, ftp):
        """Der Datenkanal hat keine Anmeldung: nur die Adresse des Steuerkanals darf ihn nutzen."""
        printer, proxy, _ask = await ftp()
        port = await proxy._create_data_proxy(LOCAL, _port(printer.data), {"prot": "C", "client_ip": "10.9.9.9"})
        reader, writer = await asyncio.open_connection(LOCAL, port)
        assert await asyncio.wait_for(reader.read(), 5) == b""
        writer.close()
        assert printer.uploads == []

    async def test_the_data_port_serves_only_one_connection(self, ftp):
        printer, _proxy, ask = await ftp()
        port = _pasv_port(await ask(b"PASV"))
        _reader, writer = await asyncio.open_connection(LOCAL, port)
        writer.write(b"erste")
        await writer.drain()
        await _until(lambda: printer.uploads)
        with pytest.raises(OSError):
            await asyncio.wait_for(asyncio.open_connection(LOCAL, port), 5)
        writer.close()

    async def test_protection_level_is_tracked(self, certs):
        proxy = FTPTLSProxy("FTP", 0, LOCAL, 1, *certs, bind_address=LOCAL)
        proxy._running = True

        class Sink:
            data = b""

            def write(self, chunk):
                self.data += chunk

            async def drain(self):
                pass

        for command, level in ((b"PROT P\r\n", "P"), (b"prot c\r\n", "C")):
            reader, sink, state = asyncio.StreamReader(), Sink(), {"prot": "?"}
            reader.feed_data(command + b"NOOP")
            reader.feed_eof()
            await proxy._forward_ftp_commands(reader, sink, "test", state)
            assert state["prot"] == level
            assert sink.data == command + b"NOOP", "auch eine Zeile ohne Zeilenende muss ankommen"

    @pytest.mark.parametrize("line", [b"227 ohne Adresse", b"229 ohne Port", b"200 ok", b"227 \xff\xfe"])
    async def test_unreadable_replies_pass_unchanged(self, certs, line):
        proxy = FTPTLSProxy("FTP", 0, LOCAL, 1, *certs, bind_address=LOCAL)
        assert await proxy._maybe_rewrite_pasv(line, LOCAL, {"prot": "C"}) == line
