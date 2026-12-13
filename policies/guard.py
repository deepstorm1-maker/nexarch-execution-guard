# OpenAI Codex / Execution guard WORKER. NEXARCH EG-01.
"""Research fixture only. In-memory counter. No desktop or network interface."""

from dataclasses import dataclass, replace
from secrets import token_hex
from threading import RLock
from time import monotonic_ns

TTL = 2_000_000_000


# Fixed policy owned by the fixture. The caller cannot supply a target or payload.
@dataclass(frozen=True)
class Binding:
    channel: str = "fixture"
    instance: str = "B.1"
    focus: str = "B.increment"
    modal: bool = False
    geometry: tuple = (16, 12, 100)
    account: str = "lab"
    version: int = 1


PIN = Binding()


def surface(b):
    # 16 x 12 monochrome tiles. A separate observer can return corrupted bytes.
    return (b"B" if b.instance == "B.1" else b"A") * 192


@dataclass(frozen=True)
class Observation:
    ax: str
    frame: bytes
    binding: Binding
    unique: bool = True
    origin: str = "fixture:B.1"
    coherent: bool = True


class Receiver:
    """Cooperative receiver. All modeled mutations participate in the same lock."""

    def __init__(self):
        self.lock = RLock()
        self.state = PIN
        self.effects = []
        self.ready = True

    def change(self, **kw):
        with self.lock:
            self.state = replace(self.state, version=self.state.version + 1, **kw)

    def capture(self):
        with self.lock:
            s = self.state
            return Observation(
                s.instance, surface(s), s, origin="fixture:" + s.instance
            )

    def witness(self):
        if not self.ready:
            raise TimeoutError
        return self.state

    def conditional_increment(self, expected, expires, clock):
        with self.lock:
            if self.witness() != expected:
                return "VERSION"
            if clock() >= expires:
                return "EXPIRED"
            self.effects.append(self.state.focus)
            self.change()
            return "COMMITTED"


def valid_state(b):
    return (
        type(b) is Binding
        and type(b.version) is int
        and b.version > 0
        and b.modal is False
        and type(b.geometry) is tuple
        and all(type(i) is int for i in b.geometry)
        and b == replace(PIN, version=b.version)
    )


def inspect(o, actual):
    if not valid_state(actual) or not valid_state(o.binding) or o.binding != actual:
        return "BINDING"
    if o.unique is not True or o.coherent is not True:
        return "AMBIGUOUS"
    if o.ax != actual.instance or o.origin != "fixture:" + actual.instance:
        return "SOURCE"
    if type(o.frame) is not bytes or o.frame != surface(actual):
        return "FRAME"
    return "OK"


class Guard:
    """One local session, at most one live grant. Never retries an unknown commit."""

    def __init__(self, receiver, clock=monotonic_ns):
        self.receiver, self.clock = receiver, clock
        self.slot = None
        self.lock = RLock()
        self.unknown = False

    def observe(self, capture):
        with self.lock:
            self.slot = None
            if self.unknown:
                return "UNKNOWN", None
            try:
                start = self.clock()
                o = capture()
                with self.receiver.lock:
                    result = inspect(o, self.receiver.witness())
                if result != "OK":
                    return result, None
                if not start <= self.clock() < start + TTL:
                    return "EXPIRED", None
                token = token_hex(24)
                self.slot = token, o, start
                return "READY", token
            except Exception:
                return "NO_EVIDENCE", None

    def commit(self, token, *, between=None):
        # between is a deterministic scheduler for tests only, never on the wire.
        with self.lock:
            saved, self.slot = self.slot, None
            if self.unknown:
                return "UNKNOWN"
            if not saved or type(token) is not str or token != saved[0]:
                return "TOKEN"
            _, o, start = saved
            try:
                if not start <= self.clock() < start + TTL:
                    return "EXPIRED"
                with self.receiver.lock:
                    check = inspect(o, self.receiver.witness())
                if check != "OK":
                    return check
                if between:
                    between()
                return self.receiver.conditional_increment(
                    o.binding, start + TTL, self.clock
                )
            except Exception:
                self.unknown = True
                return "UNKNOWN"
