"""`houselib.agent.proxy`: the CONNECT-only allowlist proxy in front of Signal job containers."""
import socket
import threading
import unittest
from unittest import mock

from houselib.agent import proxy as agentproxy


class AllowTest(unittest.TestCase):
    def test_allowed(self):
        allow = {"api.anthropic.com", "pypi.org"}
        self.assertTrue(agentproxy.allowed("api.anthropic.com", 443, allow))
        self.assertTrue(agentproxy.allowed("API.Anthropic.com.", 443, allow))
        for host, port in (("api.anthropic.com.evil.io", 443), ("evil.io", 443), ("pypi.org", 80),
                           ("xapi.anthropic.com", 443), ("", 443)):
            self.assertFalse(agentproxy.allowed(host, port, allow), (host, port))


class ServeTest(unittest.TestCase):
    def setUp(self):
        self.server = agentproxy.make_server("127.0.0.1", 0, {"allowed.invalid"})
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def ask(self, request: bytes) -> bytes:
        with socket.create_connection(("127.0.0.1", self.port), timeout=5) as s:
            s.sendall(request)
            return s.recv(200)

    def test_refused_host_gets_403(self):
        self.assertTrue(self.ask(b"CONNECT example.com:443 HTTP/1.1\r\nHost: example.com:443\r\n\r\n")
                        .startswith(b"HTTP/1.1 403"))

    def test_plain_get_gets_405(self):
        self.assertTrue(self.ask(b"GET http://example.com/ HTTP/1.1\r\nHost: example.com\r\n\r\n")
                        .startswith(b"HTTP/1.1 405"))

    def test_allowed_host_tunnels(self):
        upstream = socket.socket()
        upstream.bind(("127.0.0.1", 0))
        upstream.listen(1)
        up_port = upstream.getsockname()[1]

        def echo():
            conn, _ = upstream.accept()
            conn.sendall(b"hello from upstream")
            conn.close()
        threading.Thread(target=echo, daemon=True).start()
        self.server.resolve = lambda host, port: ("127.0.0.1", up_port)
        self.server.ports = {443}
        reply = self.ask(b"CONNECT allowed.invalid:443 HTTP/1.1\r\nHost: allowed.invalid:443\r\n\r\n")
        self.assertTrue(reply.startswith(b"HTTP/1.1 200"), reply)
        upstream.close()

    def test_oversized_header_gets_431(self):
        errors = []
        self.server.handle_error = lambda request, client_address: errors.append(client_address)

        def no_upstream(host, port):
            raise AssertionError("upstream must not be contacted")
        self.server.resolve = no_upstream
        head = b"CONNECT allowed.invalid:443 HTTP/1.1\r\nX: "
        reply = self.ask(head + b"a" * (agentproxy.HEADER_MAX - len(head)))
        self.assertTrue(reply.startswith(b"HTTP/1.1 431"), reply)
        self.assertEqual(errors, [])

    def test_silent_client_is_dropped(self):
        with (mock.patch.object(agentproxy, "HEADER_TIMEOUT_S", 0.2),
              socket.create_connection(("127.0.0.1", self.port), timeout=2) as s):
            self.assertEqual(s.recv(200), b"")


if __name__ == "__main__":
    unittest.main()


class QuietErrorsTest(unittest.TestCase):
    def test_client_reset_logs_one_line_not_a_traceback(self):
        import contextlib
        import io
        server = agentproxy.make_server("127.0.0.1", 0, set())
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            try:
                raise ConnectionResetError(104, "Connection reset by peer")
            except ConnectionResetError:
                server.handle_error(None, ("1.2.3.4", 5))
        server.server_close()
        self.assertNotIn("Traceback", err.getvalue())
        self.assertIn("agentproxy:", err.getvalue())
