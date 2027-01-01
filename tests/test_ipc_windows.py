from __future__ import annotations

import json
import socket
import struct
from types import SimpleNamespace


def test_sidecar_ipc_tcp_endpoint_answers_ping(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    from graphmatrix.bridge import ipc_server

    monkeypatch.setattr(ipc_server, "_USE_TCP", True)
    runtime = SimpleNamespace(
        state=SimpleNamespace(
            project=SimpleNamespace(name="Demo"),
            project_path="",
        )
    )
    server = ipc_server.SidecarIpc(runtime, object(), lambda event: None)
    server.start()
    try:
        endpoint = json.loads(server._endpoint_file.read_text(encoding="utf-8"))
        assert endpoint["kind"] == "tcp"
        assert endpoint["host"] == "127.0.0.1"
        assert endpoint["port"] > 0
        with socket.create_connection(
            (endpoint["host"], endpoint["port"]), timeout=5
        ) as sock:
            sock.sendall(
                json.dumps({"op": "ping", "token": endpoint["token"]}).encode() + b"\n"
            )
            response = json.loads(sock.recv(65536).split(b"\n", 1)[0])
        assert response["ok"] is True
        assert response["project"] == "Demo"
        with socket.create_connection(
            (endpoint["host"], endpoint["port"]), timeout=5
        ) as sock:
            sock.sendall(b'{"op":"ping"}\n')
            denied = json.loads(sock.recv(65536).split(b"\n", 1)[0])
        assert denied["ok"] is False
        assert "unauthorized" in denied["error"]
    finally:
        server.close()
    assert not server._endpoint_file.exists()


def test_encode_png_writes_valid_header(tmp_path):
    from graphmatrix.bridge.ipc_server import _encode_png

    out = tmp_path / "shot.png"
    # 2x2 BGR bottom-up pixels with 8-byte padded stride.
    rows = bytes([0, 0, 255, 0, 255, 0, 0, 0]) + bytes([255, 0, 0, 255, 255, 255, 0, 0])
    _encode_png(out, 2, 2, rows, 8)
    data = out.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    assert struct.unpack(">II", data[16:24]) == (2, 2)
