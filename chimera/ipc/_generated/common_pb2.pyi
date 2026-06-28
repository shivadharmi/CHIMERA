import datetime

from google.protobuf import timestamp_pb2 as _timestamp_pb2
from google.protobuf.internal import containers as _containers
from google.protobuf.internal import enum_type_wrapper as _enum_type_wrapper
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class Capability(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    CAPABILITY_UNSPECIFIED: _ClassVar[Capability]
    CAPABILITY_AX: _ClassVar[Capability]
    CAPABILITY_SCREEN: _ClassVar[Capability]
    CAPABILITY_APPLESCRIPT: _ClassVar[Capability]
    CAPABILITY_FSEVENTS: _ClassVar[Capability]
    CAPABILITY_CDP: _ClassVar[Capability]
    CAPABILITY_CONSOLE: _ClassVar[Capability]
    CAPABILITY_MOUSE: _ClassVar[Capability]
CAPABILITY_UNSPECIFIED: Capability
CAPABILITY_AX: Capability
CAPABILITY_SCREEN: Capability
CAPABILITY_APPLESCRIPT: Capability
CAPABILITY_FSEVENTS: Capability
CAPABILITY_CDP: Capability
CAPABILITY_CONSOLE: Capability
CAPABILITY_MOUSE: Capability

class HealthRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class HealthResponse(_message.Message):
    __slots__ = ("agent_name", "version", "build_sha", "started_at", "os_version", "capabilities")
    AGENT_NAME_FIELD_NUMBER: _ClassVar[int]
    VERSION_FIELD_NUMBER: _ClassVar[int]
    BUILD_SHA_FIELD_NUMBER: _ClassVar[int]
    STARTED_AT_FIELD_NUMBER: _ClassVar[int]
    OS_VERSION_FIELD_NUMBER: _ClassVar[int]
    CAPABILITIES_FIELD_NUMBER: _ClassVar[int]
    agent_name: str
    version: str
    build_sha: str
    started_at: _timestamp_pb2.Timestamp
    os_version: str
    capabilities: _containers.RepeatedScalarFieldContainer[Capability]
    def __init__(self, agent_name: _Optional[str] = ..., version: _Optional[str] = ..., build_sha: _Optional[str] = ..., started_at: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., os_version: _Optional[str] = ..., capabilities: _Optional[_Iterable[_Union[Capability, str]]] = ...) -> None: ...

class AgentError(_message.Message):
    __slots__ = ("code", "message", "details")
    class Code(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
        __slots__ = ()
        CODE_UNSPECIFIED: _ClassVar[AgentError.Code]
        CODE_PERMISSION_DENIED: _ClassVar[AgentError.Code]
        CODE_NOT_FOUND: _ClassVar[AgentError.Code]
        CODE_TIMEOUT: _ClassVar[AgentError.Code]
        CODE_INTERNAL: _ClassVar[AgentError.Code]
        CODE_UNAUTHENTICATED: _ClassVar[AgentError.Code]
        CODE_UNIMPLEMENTED: _ClassVar[AgentError.Code]
    CODE_UNSPECIFIED: AgentError.Code
    CODE_PERMISSION_DENIED: AgentError.Code
    CODE_NOT_FOUND: AgentError.Code
    CODE_TIMEOUT: AgentError.Code
    CODE_INTERNAL: AgentError.Code
    CODE_UNAUTHENTICATED: AgentError.Code
    CODE_UNIMPLEMENTED: AgentError.Code
    class DetailsEntry(_message.Message):
        __slots__ = ("key", "value")
        KEY_FIELD_NUMBER: _ClassVar[int]
        VALUE_FIELD_NUMBER: _ClassVar[int]
        key: str
        value: str
        def __init__(self, key: _Optional[str] = ..., value: _Optional[str] = ...) -> None: ...
    CODE_FIELD_NUMBER: _ClassVar[int]
    MESSAGE_FIELD_NUMBER: _ClassVar[int]
    DETAILS_FIELD_NUMBER: _ClassVar[int]
    code: AgentError.Code
    message: str
    details: _containers.ScalarMap[str, str]
    def __init__(self, code: _Optional[_Union[AgentError.Code, str]] = ..., message: _Optional[str] = ..., details: _Optional[_Mapping[str, str]] = ...) -> None: ...
