import http.server, sys

OUT = sys.argv[1]


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        with open(OUT, "a") as f:
            f.write(self.path + "\n")
        body = b"ok"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


http.server.ThreadingHTTPServer(("127.0.0.1", 47555), H).serve_forever()
