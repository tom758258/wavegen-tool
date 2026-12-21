"""Core VISA doubles for recording commands and injecting failures."""


USB_RESOURCE = "USB0::0x0000::0x0000::MY00000000::INSTR"
VALID_IDN = "KEYSIGHT TECHNOLOGIES,33521B,MY00000000,1.00-0.00-0.00"


class FakeSession:
    def __init__(
        self,
        response=VALID_IDN,
        *,
        query_error=None,
        responses_by_command=None,
        query_errors_by_command=None,
        write_error=None,
        close_error=None,
        control_ren_error=None,
        events=None,
    ):
        self.response = response
        self.query_error = query_error
        self.responses_by_command = responses_by_command or {}
        self.query_errors_by_command = query_errors_by_command or {}
        self.write_error = write_error
        self.close_error = close_error
        self.control_ren_error = control_ren_error
        self.timeout = None
        self.baud_rate = 4800
        self.read_termination = "existing read"
        self.write_termination = "existing write"
        self.queries = []
        self.writes = []
        self.events = events if events is not None else []
        self.control_ren_calls = []
        self.close_calls = 0

    def query(self, command):
        self.queries.append(command)
        self.events.append(("query", command))
        if command in self.query_errors_by_command:
            raise self.query_errors_by_command[command]
        if self.query_error is not None:
            raise self.query_error
        if command in self.responses_by_command:
            return self.responses_by_command[command]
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
        self.close_calls += 1
        self.events.append(("close",))
        if self.close_error is not None:
            raise self.close_error

    def write(self, command):
        self.writes.append(command)
        self.events.append(("write", command))
        if self.write_error is not None:
            raise self.write_error

    def clear(self):
        raise AssertionError("clear must not be called")

    def control_ren(self, mode):
        self.control_ren_calls.append(mode)
        self.events.append(("control_ren", mode))
        if self.control_ren_error is not None:
            raise self.control_ren_error

    def read_stb(self):
        raise AssertionError("read_stb must not be called")


class FakeManager:
    def __init__(
        self,
        session=None,
        *,
        resources=(),
        list_error=None,
        sessions_by_resource=None,
        open_errors=None,
        open_error=None,
        close_error=None,
        events=None,
    ):
        self.session = session or FakeSession()
        self.resources = resources
        self.list_error = list_error
        self.sessions_by_resource = sessions_by_resource or {}
        self.open_errors = open_errors or {}
        self.open_error = open_error
        self.close_error = close_error
        self.events = events if events is not None else []
        self.list_calls = 0
        self.opened_resources = []
        self.open_calls = []
        self.close_calls = 0

    def list_resources(self):
        self.list_calls += 1
        if self.list_error is not None:
            raise self.list_error
        return self.resources

    def open_resource(self, resource, **kwargs):
        self.opened_resources.append(resource)
        self.open_calls.append((resource, kwargs))
        if resource in self.open_errors:
            raise self.open_errors[resource]
        if self.open_error is not None:
            raise self.open_error
        return self.sessions_by_resource.get(resource, self.session)

    def close(self):
        self.close_calls += 1
        self.events.append(("manager_close",))
        if self.close_error is not None:
            raise self.close_error


class RecordingFactory:
    def __init__(self, manager):
        self.manager = manager
        self.calls = []

    def __call__(self, pyvisa_library):
        self.calls.append(pyvisa_library)
        return self.manager


def fake_connection():
    manager = FakeManager()
    return manager.session, manager
