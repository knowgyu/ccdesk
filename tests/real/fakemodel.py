"""A local stand-in for the model API. It costs nothing and needs no login.

The latest prompt picks the behaviour:
  SLOW     streams an answer until `finish` is set (busy, and something to interrupt)
  WORKTREE asks to move into a new git worktree called "pay-fix"
  CALL name {json}  calls that tool with that input
  RUNTOOL  asks to run a Bash command, which makes Claude Code ask for permission
  other    a short plain answer

It also acts as the HTTPS proxy for Claude Code: every outside connection is
refused and its address kept in `blocked`.
"""
import json
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SLOW_SECONDS = 60
TOOL_COMMAND = "touch ccdesk_probe_file"


def latest_prompt(messages):
    """What the user typed last, or "" when the last thing sent is a tool result."""
    content = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
    if isinstance(content, str):
        return content
    for block in reversed(content):
        if block["type"] == "tool_result":
            return ""
        if block["type"] == "text" and not block["text"].lstrip().startswith("<"):
            return block["text"]
    return ""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_CONNECT(self):
        self.server.model.blocked.append(self.path)
        self.send_error(403)

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def do_GET(self):
        self.server.model.other.append(self.path)
        self.send_error(404)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or "{}")
        if "count_tokens" in self.path:
            return self.reply_json({"input_tokens": 10})
        if "/v1/messages" not in self.path:
            self.server.model.other.append(self.path)
            return self.send_error(404)
        self.server.model.requests.append(body)
        tools = [t.get("name") for t in body.get("tools", [])]
        prompt = latest_prompt(body["messages"])
        try:
            if "Bash" in tools and "RUNTOOL" in prompt:
                self.stream(body, tool=("Bash", {"command": TOOL_COMMAND, "description": "probe"}))
            elif tools and prompt.startswith("CALL "):
                _, name, given = prompt.split(" ", 2)
                self.stream(body, tool=(name, json.loads(given)))
            elif tools and "WORKTREE" in prompt:  # 목록에는 없지만 부르면 되는 도구다.
                self.stream(body, tool=("EnterWorktree", {"name": "pay-fix"}))
            elif tools and "SLOW" in prompt:
                self.stream(body, words=SLOW_SECONDS * 5, pause=0.2)
            else:
                self.stream(body)
        except (BrokenPipeError, ConnectionResetError):
            pass  # Esc closes the connection

    def reply_json(self, value):
        data = json.dumps(value).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def stream(self, body, tool=None, words=0, pause=0):
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.end_headers()
        self.event("message_start", message={
            "id": "msg_" + uuid.uuid4().hex, "type": "message", "role": "assistant",
            "model": body.get("model"), "content": [], "stop_reason": None,
            "stop_sequence": None, "usage": {"input_tokens": 10, "output_tokens": 1}})
        if tool:
            block = {"type": "tool_use", "id": "toolu_" + uuid.uuid4().hex, "name": tool[0], "input": {}}
            deltas = [{"type": "input_json_delta", "partial_json": json.dumps(tool[1])}]
        else:
            block = {"type": "text", "text": ""}
            deltas = [{"type": "text_delta", "text": t} for t in ["slow "] * words + ["fake answer"]]
        self.event("content_block_start", index=0, content_block=block)
        for delta in deltas:
            self.event("content_block_delta", index=0, delta=delta)
            if pause and self.server.model.finish.wait(pause):
                break
        self.event("content_block_stop", index=0)
        self.event("message_delta", usage={"output_tokens": 5}, delta={
            "stop_reason": "tool_use" if tool else "end_turn", "stop_sequence": None})
        self.event("message_stop")

    def event(self, name, **data):
        self.wfile.write(f"event: {name}\ndata: {json.dumps(dict(data, type=name))}\n\n".encode())
        self.wfile.flush()


class FakeModel:
    def __init__(self, port=0):
        self.requests, self.blocked, self.other = [], [], []
        self.finish = threading.Event()  # set: SLOW answers end now
        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.server.daemon_threads = True
        self.server.model = self
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def start(self):
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


if __name__ == "__main__":
    model = FakeModel(int(sys.argv[1]) if len(sys.argv) > 1 else 0)
    print(model.url, flush=True)
    model.server.serve_forever()
