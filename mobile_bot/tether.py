"""Loopback SOCKS5 for manual website checks through a verified USB tether."""

import asyncio
import ipaddress
import socket
from contextlib import closing

from . import device_manager as dm

URL = "socks5://127.0.0.1:8888"


async def pipe(source, destination):
    while chunk := await asyncio.wait_for(source.read(65536), 120):
        destination.write(chunk)
        await destination.drain()


async def dial(index, host, port):
    if port not in (80, 443):
        raise ValueError("Only web traffic is supported")
    loop = asyncio.get_running_loop()
    addresses = await loop.getaddrinfo(
        host, port, family=socket.AF_INET, type=socket.SOCK_STREAM
    )
    for *_, address in addresses:
        ip = ipaddress.ip_address(address[0])
        if not ip.is_global or ip.is_multicast:
            continue
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.setblocking(False)
            # macOS netinet/in.h IP_BOUND_IF. No fallback to the default interface.
            sock.setsockopt(
                socket.IPPROTO_IP, getattr(socket, "IP_BOUND_IF", 25), index
            )
            await loop.sock_connect(sock, address)
            return await asyncio.open_connection(sock=sock)
        except BaseException:
            sock.close()
            raise
    raise ValueError("No public IPv4 target")


class Bridge:
    def __init__(self):
        self.server = None
        self.serial = None
        self.connections = set()
        self.watch = None
        self.interface = None

    async def start(self, serial):
        interface = await asyncio.to_thread(dm.tether_interface, serial)
        if self.server:
            if self.serial != serial or self.interface != interface:
                raise RuntimeError("Disconnect the previous phone bridge first")
            return
        self.server = await asyncio.start_server(self.handle, "127.0.0.1", 8888)
        self.serial = serial
        self.interface = interface
        self.watch = asyncio.create_task(self.monitor())

    async def monitor(self):
        while self.server:
            await asyncio.sleep(10)
            try:
                if (
                    await asyncio.to_thread(dm.tether_interface, self.serial)
                    == self.interface
                ):
                    continue
            except Exception:
                pass
            await self.stop()
            return

    async def stop(self):
        if self.watch and self.watch is not asyncio.current_task():
            self.watch.cancel()
        if self.server:
            self.server.close()
        for job in list(self.connections):
            job.cancel()
        self.server = self.interface = self.watch = self.serial = None

    async def handle(self, reader, writer):
        if not self.interface or len(self.connections) >= 128:
            writer.close()
            return
        task = asyncio.current_task()
        self.connections.add(task)
        transfers = []
        try:
            with closing(writer):
                async with asyncio.timeout(18):
                    version, size = await reader.readexactly(2)
                    if version != 5 or 0 not in await reader.readexactly(size):
                        writer.write(b"\x05\xff")
                        return
                    writer.write(b"\x05\0")
                    await writer.drain()
                    version, command, _, kind = await reader.readexactly(4)
                    if version != 5 or command != 1 or kind not in (1, 3):
                        return
                    if kind == 1:
                        host = socket.inet_ntoa(await reader.readexactly(4))
                    else:
                        length = (await reader.readexactly(1))[0]
                        host = (await reader.readexactly(length)).decode("ascii")
                    port = int.from_bytes(await reader.readexactly(2), "big")
                    upstream, out = await dial(self.interface[0], host, port)
                with closing(out):
                    writer.write(b"\x05\0\0\x01" + bytes(6))
                    transfers = [
                        asyncio.create_task(pipe(reader, out)),
                        asyncio.create_task(pipe(upstream, writer)),
                    ]
                    await asyncio.wait(transfers, return_when=asyncio.FIRST_COMPLETED)
        except (OSError, ValueError, asyncio.IncompleteReadError):
            pass
        finally:
            for job in transfers:
                job.cancel()
            await asyncio.gather(*transfers, return_exceptions=True)
            self.connections.discard(task)
