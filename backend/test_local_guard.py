"""Security boundary tests; no real database or snapshots are touched."""

import unittest

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from local_guard import LocalRequestGuard


app = FastAPI()
app.add_middleware(LocalRequestGuard)


@app.post("/upload")
async def upload(request: Request):
    return {"bytes": len(await request.body())}


class LocalGuardTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app, base_url="http://127.0.0.1:8000")

    def tearDown(self):
        self.client.close()

    def test_local_frontend_and_cli_can_write(self):
        for origin in (None, "http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:8000"):
            headers = {"Origin": origin} if origin else {}
            response = self.client.post("/upload", headers=headers, files={"file": ("test.txt", b"test")})
            self.assertEqual(response.status_code, 200, origin)

    def test_foreign_or_null_origin_cannot_submit_multipart(self):
        for origin in ("https://example.com", "http://localhost:5174", "null", "http://localhost:5173.example.com"):
            response = self.client.post("/upload", headers={"Origin": origin}, files={"file": ("test.txt", b"test")})
            self.assertEqual(response.status_code, 403, origin)

    def test_host_validation_blocks_dns_rebinding_and_invalid_ports(self):
        for host in ("evil.example", "localhost.evil.example", "127.0.0.1.evil.example", "localhost:0", "localhost:65536", "127.1", "localhost@evil.example"):
            response = self.client.post("/upload", headers={"Host": host}, content=b"test")
            self.assertEqual(response.status_code, 400, host)
        for host in ("localhost", "LOCALHOST:8000", "127.0.0.1:5173"):
            response = self.client.post("/upload", headers={"Host": host}, content=b"test")
            self.assertEqual(response.status_code, 200, host)

    def test_duplicate_origin_is_rejected(self):
        response = self.client.post("/upload", headers=[("Origin", "http://localhost:5173"), ("Origin", "https://evil.example")])
        self.assertEqual(response.status_code, 403)


if __name__ == "__main__":
    unittest.main()
