"""Query ty about Python source without starting an editor or creating a file.

`query` sends each request to a single in-memory document. Calls from different threads are serialized. The server starts on first use, restarts after a working directory change and exits after 10 idle seconds. Use `shutdown` to release it sooner."""
# - title: The ty language server

import json, subprocess
from concurrent.futures import Future
from threading import Timer
from time import monotonic

from fastcore.utils import *

__all__ = ['available', 'query', 'submit', 'shutdown']

LspResult = dict | list | None

def available() -> bool:
    "Return whether the optional `ty` package and binary are available."
    try:
        from ty import find_ty_bin
        find_ty_bin()
        return True
    except (ImportError, FileNotFoundError): return False

class _Ty:
    def __init__(self, root:Path):
        from ty import find_ty_bin
        store_attr(seq=0)
        self.proc = subprocess.Popen([find_ty_bin(), 'server'], cwd=root,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def initialize(self):
        root = self.root.as_uri()
        self.uri = root+'/__jety__.py'
        caps = dict(general=dict(positionEncodings=['utf-32']))
        opts = dict(completions=dict(autoImport=False), configuration=dict(environment=dict(python=sys.executable)))
        self.ask('initialize', processId=None, rootUri=root, capabilities=caps,
            workspaceFolders=[dict(uri=root, name='jety')], initializationOptions=opts)
        self.send(method='initialized', params={})
        doc = dict(uri=self.uri, languageId='python', version=1, text='')
        self.send(method='textDocument/didOpen', params=dict(textDocument=doc))

    def send(self, **msg):
        data = json.dumps(dict(jsonrpc='2.0', **msg)).encode()
        self.proc.stdin.write(f'Content-Length: {len(data)}\r\n\r\n'.encode() + data)
        self.proc.stdin.flush()

    def ask(self, method:str, **params) -> LspResult:
        self.seq += 1
        self.send(id=self.seq, method=method, params=params or None)
        out = self.proc.stdout
        while True:
            header = out.readline()
            if not header: raise EOFError('ty exited')
            size = int(header.split(b':')[1])
            while out.readline().strip(): pass
            msg = json.loads(out.read(size))
            if 'method' in msg:
                if 'id' in msg: self.send(id=msg['id'], result=None)
                continue
            if 'error' in msg: raise RuntimeError(msg['error'])
            return msg['result']

    def query(self, method:str, source:str, pos:int) -> LspResult:
        doc = dict(uri=self.uri, version=self.seq+1)
        self.send(method='textDocument/didChange', params=dict(textDocument=doc, contentChanges=[dict(text=source)]))
        position = dict(line=source.count('\n', 0, pos), character=pos-source.rfind('\n', 0, pos)-1)
        return self.ask('textDocument/'+method, textDocument=dict(uri=self.uri), position=position)

    def run(self, args:tuple|None, deadline:float) -> LspResult:
        "The watchdog must also bound initialization and the shutdown handshake."
        remaining = deadline-monotonic()
        if remaining<=0: raise TimeoutError('ty request expired in queue')
        timer = Timer(remaining, self.proc.kill)
        timer.start()
        try:
            if not args:
                self.ask('shutdown')
                self.send(method='exit')
                self.proc.wait()
            else:
                if not self.seq: self.initialize()
                return self.query(*args)
        except (EOFError, OSError):
            if monotonic() >= deadline: raise TimeoutError('ty server timed out') from None
            raise
        finally: timer.cancel()

    def close(self):
        with self.proc:
            if self.proc.poll() is None:
                try: self.run(None, monotonic()+1)
                except (OSError, EOFError, RuntimeError): self.proc.kill()

_worker = WarmWorker(_Ty, key=Path.cwd)

def submit(method:str, source:str, pos:int=None, timeout:float=5) -> Future[LspResult]:
    "Submit a ty request and return its concurrent future. The timeout includes queueing."
    args = method,source,ifnone(pos, len(source))
    return _worker.submit(_Ty.run, args, monotonic()+timeout)

def query(
    method:str, # LSP textDocument method, e.g. 'completion', 'signatureHelp' or 'hover'
    source:str, # Entire Python document, including any code after the cursor
    pos:int=None, # Python character offset, defaulting to the end of the source
    timeout:float=5, # Seconds allowed for the request
) -> LspResult:
    """Return ty's unmodified LSP result, or `None` when ty returns null.

    For example, `query('completion', 'from pathlib import Pa')` asks for import suggestions. Automatic imports are disabled."""
    return submit(method, source, pos, timeout).result()

def shutdown() -> None:
    "Close and reap the shared ty process after pending requests. A new query can start it again."
    _worker.shutdown()
