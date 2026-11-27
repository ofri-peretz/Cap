"""Minimal local Cap server so Instant Mode can record and upload on a test box.

mockcap.py <port> <log>. Accepts the desktop upload routes the app uses (new id, create, multipart,
signed PUT, recording-complete with a verified receipt) and answers everything else with 404.
Nothing leaves the machine.
"""
import hashlib, json, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

PORT = int(sys.argv[1])
LOG = open(sys.argv[2], "a", buffering=1)
URL = f"http://127.0.0.1:{PORT}"
lock = threading.Lock()
state = {"next": 0, "uploads": {}, "objects": {}}


def log(msg):
    LOG.write(msg + "\n")


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def body(self):
        n = int(self.headers.get("content-length") or 0)
        return self.rfile.read(n) if n else b""

    def reply(self, status, value=None, headers=()):
        data = b"" if value is None else json.dumps(value).encode()
        self.send_response(status)
        for k, v in headers:
            self.send_header(k, v)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def handle_any(self):
        u = urlparse(self.path)
        path, q = u.path, {k: v[0] for k, v in parse_qs(u.query).items()}
        raw = self.body()
        log(f"{self.command} {path} {len(raw)}")
        with lock:
            if self.command == "PUT" and path.startswith("/s3mp/"):
                upload_id, number = path[6:].split("/", 1)
                etag = hashlib.md5(raw).hexdigest()
                up = state["uploads"].setdefault(upload_id, {"parts": {}, "video": ""})
                up["parts"][int(number)] = (etag, raw)
                return self.reply(200, None, [("ETag", f'"{etag}"')])
            if self.command == "PUT" and path.startswith("/s3/"):
                state["objects"][path[4:]] = raw
                return self.reply(200, None, [("ETag", f'"{hashlib.md5(raw).hexdigest()}"')])
            try:
                req = json.loads(raw) if raw else {}
            except Exception:
                req = {}
            key = (self.command, path)
            if key == ("GET", "/api/desktop/video/new-id"):
                state["next"] += 1
                return self.reply(200, {"id": f"rcvideo{state['next']:04}"})
            if key == ("GET", "/api/desktop/video/create"):
                vid = q.get("videoId")
                if not vid:
                    state["next"] += 1
                    vid = f"rcvideo{state['next']:04}"
                return self.reply(200, {"id": vid})
            if key == ("POST", "/api/upload/multipart/initiate"):
                state["next"] += 1
                uid = f"upload{state['next']:04}"
                state["uploads"][uid] = {"parts": {}, "video": req.get("videoId", "")}
                return self.reply(200, {"uploadId": uid})
            if key == ("POST", "/api/upload/multipart/presign-part"):
                return self.reply(200, {"presignedUrl": f"{URL}/s3mp/{req.get('uploadId')}/{req.get('partNumber')}"})
            if key == ("POST", "/api/upload/multipart/complete"):
                up = state["uploads"].get(req.get("uploadId"), {"parts": {}, "video": ""})
                obj = b"".join(up["parts"][n][1] for n in sorted(up["parts"]))
                ident = f'"{hashlib.md5(obj).hexdigest()}-{len(up["parts"])}"'
                state["objects"][f"{up['video']}/result.mp4"] = obj
                return self.reply(200, {"success": True, "objectIdentity": ident})
            if key == ("POST", "/api/upload/multipart/abort"):
                return self.reply(200, {"success": True})
            if key == ("POST", "/api/upload/signed"):
                return self.reply(200, {"presignedPutData": {"url": f"{URL}/s3/{req.get('videoId')}/{req.get('subpath')}", "headers": {}}})
            if key == ("POST", "/api/upload/signed/batch"):
                vid = req.get("videoId")
                return self.reply(200, {"urls": {s: f"{URL}/s3/{vid}/{s}" for s in req.get("subpaths", [])}})
            if key == ("POST", "/api/upload/recording-complete"):
                ver = req.get("verification")
                if not ver:
                    return self.reply(200, {"success": True})
                art = ver.get("artifact", {})
                vid = req.get("videoId")
                size = art.get("fileSize")
                if size is None:
                    size = sum(len(v) for k, v in state["objects"].items()
                               if k.startswith(f"{vid}/") and not k.endswith((".json",)))
                need = ver.get("requiredAudio", False)
                return self.reply(200, {"success": True, "status": "verified", "verification": {
                    "version": 1, "videoId": vid, "artifact": art, "fileSize": size,
                    "duration": art.get("duration", 0), "hasAudio": need, "fullDecode": True,
                    "requiredAudioVerified": need}})
            if key == ("DELETE", "/api/desktop/video/delete"):
                return self.reply(200, {"success": True})
            return self.reply(404, {"error": "not found"})

    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = handle_any


ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
