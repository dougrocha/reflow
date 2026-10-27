#!/usr/bin/python3
# Independent fake `ollama serve` for the r5 review probes (not the branch's harness fake).
import http.server, json, os, signal, subprocess, sys, threading, time
LOG = os.environ["PROBE_FAKE_LOG"]
def log(**e):
    with open(LOG, "a") as f:
        f.write(json.dumps({"pid": os.getpid(), **e}) + "\n")
log(event="spawn", argv=sys.argv[1:], bind=os.environ.get("OLLAMA_HOST"), ppid=os.getppid(),
    pgid=os.getpgid(0), sid=os.getsid(0), nice=os.getpriority(os.PRIO_PROCESS, 0))
runner = None
def on_term(signum, _):
    log(event=signal.Signals(signum).name)
    if os.environ.get("PROBE_IGNORE_TERM") == "1":
        return
    os._exit(0)  # leaves the runner behind on purpose: the group kill must reach it
signal.signal(signal.SIGTERM, on_term)
signal.signal(signal.SIGINT, on_term)
if os.environ.get("PROBE_RUNNER") == "1":
    runner = subprocess.Popen([sys.executable, "-c",
        "import json,os,signal,time\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        "open(os.environ['PROBE_FAKE_LOG'],'a').write(json.dumps({'pid':os.getpid(),'event':'runner','ppid':os.getppid(),'pgid':os.getpgid(0)})+'\\n')\n"
        "time.sleep(1e6)\n"], stdin=subprocess.DEVNULL)
fail_after = os.environ.get("PROBE_FAIL_AFTER_MS")
if fail_after:
    time.sleep(int(fail_after) / 1000)
    log(event="fail")
    print("Error: fake failure before serving", file=sys.stderr, flush=True)
    sys.exit(1)
host, port = os.environ["OLLAMA_HOST"].rsplit(":", 1)
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        log(event="GET " + self.path)
        body = json.dumps({"version": "probe-fake"}).encode()
        self.send_response(200); self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_POST(self):
        n = int(self.headers.get("content-length") or 0); self.rfile.read(n)
        log(event="POST " + self.path)
        body = json.dumps({"error": "model 'x' not found"}).encode()
        self.send_response(404); self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass
try:
    srv = http.server.HTTPServer((host, int(port)), H)
except OSError as e:
    print(f"Error: listen tcp {host}:{port}: bind: {e.strerror}", file=sys.stderr, flush=True)
    sys.exit(1)
print(f"Listening on {host}:{port} (probe fake)", file=sys.stderr, flush=True)
srv.serve_forever()
