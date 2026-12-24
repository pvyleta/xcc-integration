#!/usr/bin/env python3
"""Capture every page of an XCC controller, read-only, for test fixtures.

Standard library only, so it runs anywhere that reaches the controller,
including piped into a remote interpreter::

    python3 tools/capture_pages.py 192.168.0.50 --out capture/
    ssh host 'python3 - 192.168.0.50 --tar-b64' < tools/capture_pages.py > capture.b64

It logs in, reads main.xml, every descriptor page main.xml lists (plus the
ones it does not list), and every data page a descriptor names in a
``<block data="...">``. Nothing is written to the controller. One connection,
one request at a time: the controller allows no more.

Files keep the controller's bytes, so each keeps its own encoding declaration.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import http.client
import io
import os
import re
import sys
import tarfile
import time

UNLISTED_DESCRIPTORS = ["stavjed.xml", "nast.xml", "fveinv.xml", "fvesoc.xml", "diag.xml?tab=1"]
UNLISTED_DATA = ["STATUS.XML", "FVEINV10.XML", "DIAG1.XML"]
GAP_SECONDS = 0.25


class Controller:
    def __init__(self, host: str) -> None:
        self.host = host
        self.cookie = ""
        self.conn = http.client.HTTPConnection(host, timeout=20)

    def request(
        self, method: str, path: str, body: str | None = None, redirects: int = 2
    ):
        headers = {"Cookie": self.cookie} if self.cookie else {}
        if body is not None:
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        for attempt in (1, 2):
            try:
                self.conn.request(method, "/" + path.lstrip("/"), body=body, headers=headers)
                response = self.conn.getresponse()
                data = response.read()
                break
            except (http.client.HTTPException, OSError):
                self.conn.close()
                self.conn = http.client.HTTPConnection(self.host, timeout=20)
                if attempt == 2:
                    raise
        for header, value in response.getheaders():
            if header.lower() == "set-cookie" and value.startswith("SoftPLC="):
                self.cookie = value.split(";")[0]
        time.sleep(GAP_SECONDS)
        location = response.getheader("Location") or ""
        if response.status in (301, 302, 303) and location and redirects:
            # The new web interface answers a good login with a redirect.
            path = re.sub(r"^https?://[^/]+", "", location)
            return self.request("GET", path, redirects=redirects - 1)
        return response.status, data

    def login(self, user: str, password: str) -> None:
        self.request("GET", "LOGIN.XML")
        if not self.cookie:
            raise SystemExit("no SoftPLC session cookie from LOGIN.XML")
        session_id = self.cookie.split("=", 1)[1]
        passhash = hashlib.sha1((session_id + password).encode()).hexdigest()
        status, data = self.request(
            "POST", "RPC/WEBSES/create.asp", f"USER={user}&PASS={passhash}"
        )
        if status != 200 or is_login_page(data):
            raise SystemExit(f"login refused (HTTP {status})")

    def logout(self) -> None:
        try:
            self.request("GET", "xcc/LOGOUT.HTM")
        except Exception:
            pass
        self.conn.close()


def is_login_page(data: bytes) -> bool:
    head = data[:4000].lower()
    return b"<login" in head or (b"<form" in head and b"password" in head)


def file_name(page: str) -> str:
    """okruh.xml?page=1 -> okruh.page1.xml; plain names stay as they are."""
    name, _, query = page.partition("?")
    if not query:
        return name
    stem, ext = os.path.splitext(name)
    return f"{stem}.{re.sub(r'[^A-Za-z0-9]', '', query)}{ext}"


def capture(host: str, user: str, password: str) -> tuple[dict[str, bytes], list[str]]:
    xcc = Controller(host)
    files: dict[str, bytes] = {}
    log: list[str] = []

    def fetch(page: str) -> bytes | None:
        try:
            status, data = xcc.request("GET", page)
        except Exception as err:  # keep going: one dead page must not lose the rest
            log.append(f"{page}: {err}")
            return None
        note = "login page" if is_login_page(data) else f"{len(data)} bytes"
        log.append(f"{page}: HTTP {status}, {note}")
        if status != 200 or is_login_page(data):
            return None
        files[file_name(page)] = data
        return data

    try:
        # Inside the try: a refused login still holds a session to end.
        xcc.login(user, password)
        main = fetch("main.xml") or b""
        listed = re.findall(rb'<F\b[^>]*\bU="([^"]+)"', main)
        descriptors: list[str] = []
        indexes: dict[str, list[str]] = {}
        for raw in listed:
            url = raw.decode("ascii", "replace")
            name, _, query = url.partition("?")
            if query:
                indexes.setdefault(name, []).append(query.split("=")[-1])
                # One descriptor per multi-instance page is enough; a second
                # one shows whether they really are identical.
                if len(indexes[name]) > 2:
                    continue
            if url not in descriptors:
                descriptors.append(url)
        descriptors += [p for p in UNLISTED_DESCRIPTORS if p not in descriptors]

        data_pages: list[str] = list(UNLISTED_DATA)
        for url in descriptors:
            body = fetch(url)
            if body is None:
                continue
            name = url.partition("?")[0]
            for block in dict.fromkeys(re.findall(rb'<block\b[^>]*\bdata="([^"]+)"', body)):
                base = block.decode("ascii", "replace")
                if name in indexes:
                    # Multi-instance page: the instance index follows the block name.
                    data_pages += [f"{base}{i}.XML" for i in indexes[name][:3]]
                else:
                    data_pages.append(f"{base}.XML")
        for page in dict.fromkeys(data_pages):
            fetch(page)
    finally:
        xcc.logout()
    return files, log


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("host")
    parser.add_argument("--user", default="xcc")
    parser.add_argument("--password", default="xcc")
    parser.add_argument("--out", help="directory to write the pages into")
    parser.add_argument(
        "--tar-b64", action="store_true", help="print a base64 tar.gz to stdout"
    )
    args = parser.parse_args()
    if not args.out and not args.tar_b64:
        parser.error("give --out DIR or --tar-b64")

    files, log = capture(args.host, args.user, args.password)
    files["capture.log"] = ("\n".join(log) + "\n").encode()
    print("\n".join(log), file=sys.stderr)

    if args.out:
        os.makedirs(args.out, exist_ok=True)
        for name, data in files.items():
            with open(os.path.join(args.out, name), "wb") as handle:
                handle.write(data)
    if args.tar_b64:
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
            for name, data in files.items():
                info = tarfile.TarInfo(name)
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
        sys.stdout.write(base64.encodebytes(buffer.getvalue()).decode())


if __name__ == "__main__":
    main()
