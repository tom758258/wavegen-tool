"""Direct CLI VISA doubles with a fresh log per test."""

from wavegen_tool_core import visa


USB_RESOURCE = "USB0::0x0000::0x0000::MY00000000::INSTR"
TCPIP_RESOURCE = "TCPIP0::192.0.2.10::inst0::INSTR"
VALID_IDN = "Keysight Technologies,33521B,MY00000000,1.00-0.00-0.00"


class FakeSession:
    def __init__(self, response=VALID_IDN, *, query_error=None, close_error=None):
        self.response = response
        self.query_error = query_error
        self.close_error = close_error
        self.timeout = None
        self.queries = []
        self.writes = []
        self.control_ren_calls = []
        self.closed = False

    def query(self, command):
        self.queries.append(command)
        if self.query_error is not None:
            raise self.query_error
        cmd_upper = command.strip().upper()
        if "COUPLE" in cmd_upper:
            return "0"
        if "TRACK?" in cmd_upper:
            return "OFF"
        if cmd_upper.endswith(":COMBINE:FEED?"):
            return "NONE"
        if cmd_upper.endswith(":STATE?"):
            return "0"
        return self.response

    def close(self):
        self.closed = True
        if self.close_error is not None:
            raise self.close_error

    def write(self, command):
        self.writes.append(command)

    def control_ren(self, mode):
        self.control_ren_calls.append(mode)


class FakeManager:
    def __init__(self, session=None, *, open_error=None):
        self.session = session or FakeSession()
        self.open_error = open_error
        self.closed = False
        self.opened_resources = []

    def open_resource(self, resource):
        self.opened_resources.append(resource)
        if self.open_error is not None:
            raise self.open_error
        return self.session

    def close(self):
        self.closed = True


def install_fake_manager(monkeypatch, manager):
    calls = []

    def factory(pyvisa_library):
        calls.append(pyvisa_library)
        return manager

    monkeypatch.setattr(visa, "create_resource_manager", factory)
    return calls


def setup_fake_manager(monkeypatch):
    manager = FakeManager()
    return manager, install_fake_manager(monkeypatch, manager)
