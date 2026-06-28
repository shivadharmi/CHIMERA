import datetime

from google.protobuf import duration_pb2 as _duration_pb2
from google.protobuf import timestamp_pb2 as _timestamp_pb2
from google.protobuf import struct_pb2 as _struct_pb2
from . import common_pb2 as _common_pb2
from google.protobuf.internal import containers as _containers
from google.protobuf.internal import enum_type_wrapper as _enum_type_wrapper
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class Lifecycle(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    LIFECYCLE_UNSPECIFIED: _ClassVar[Lifecycle]
    LIFECYCLE_LOAD: _ClassVar[Lifecycle]
    LIFECYCLE_DOM_CONTENT_LOADED: _ClassVar[Lifecycle]
    LIFECYCLE_NETWORK_IDLE: _ClassVar[Lifecycle]
LIFECYCLE_UNSPECIFIED: Lifecycle
LIFECYCLE_LOAD: Lifecycle
LIFECYCLE_DOM_CONTENT_LOADED: Lifecycle
LIFECYCLE_NETWORK_IDLE: Lifecycle

class AttachTargetRequest(_message.Message):
    __slots__ = ("url_prefix", "tab_id")
    URL_PREFIX_FIELD_NUMBER: _ClassVar[int]
    TAB_ID_FIELD_NUMBER: _ClassVar[int]
    url_prefix: str
    tab_id: int
    def __init__(self, url_prefix: _Optional[str] = ..., tab_id: _Optional[int] = ...) -> None: ...

class AttachTargetResponse(_message.Message):
    __slots__ = ("target_id", "tab_id", "current_url")
    TARGET_ID_FIELD_NUMBER: _ClassVar[int]
    TAB_ID_FIELD_NUMBER: _ClassVar[int]
    CURRENT_URL_FIELD_NUMBER: _ClassVar[int]
    target_id: str
    tab_id: int
    current_url: str
    def __init__(self, target_id: _Optional[str] = ..., tab_id: _Optional[int] = ..., current_url: _Optional[str] = ...) -> None: ...

class DetachTargetRequest(_message.Message):
    __slots__ = ("target_id",)
    TARGET_ID_FIELD_NUMBER: _ClassVar[int]
    target_id: str
    def __init__(self, target_id: _Optional[str] = ...) -> None: ...

class DetachTargetResponse(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class NavigateRequest(_message.Message):
    __slots__ = ("target_id", "url", "wait_for", "timeout")
    TARGET_ID_FIELD_NUMBER: _ClassVar[int]
    URL_FIELD_NUMBER: _ClassVar[int]
    WAIT_FOR_FIELD_NUMBER: _ClassVar[int]
    TIMEOUT_FIELD_NUMBER: _ClassVar[int]
    target_id: str
    url: str
    wait_for: Lifecycle
    timeout: _duration_pb2.Duration
    def __init__(self, target_id: _Optional[str] = ..., url: _Optional[str] = ..., wait_for: _Optional[_Union[Lifecycle, str]] = ..., timeout: _Optional[_Union[datetime.timedelta, _duration_pb2.Duration, _Mapping]] = ...) -> None: ...

class NavigateResponse(_message.Message):
    __slots__ = ("final_url", "response_status", "completed_at", "timed_out")
    FINAL_URL_FIELD_NUMBER: _ClassVar[int]
    RESPONSE_STATUS_FIELD_NUMBER: _ClassVar[int]
    COMPLETED_AT_FIELD_NUMBER: _ClassVar[int]
    TIMED_OUT_FIELD_NUMBER: _ClassVar[int]
    final_url: str
    response_status: int
    completed_at: _timestamp_pb2.Timestamp
    timed_out: bool
    def __init__(self, final_url: _Optional[str] = ..., response_status: _Optional[int] = ..., completed_at: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., timed_out: _Optional[bool] = ...) -> None: ...

class EvaluateRequest(_message.Message):
    __slots__ = ("target_id", "expression", "return_by_value", "await_promise", "timeout", "world_name")
    TARGET_ID_FIELD_NUMBER: _ClassVar[int]
    EXPRESSION_FIELD_NUMBER: _ClassVar[int]
    RETURN_BY_VALUE_FIELD_NUMBER: _ClassVar[int]
    AWAIT_PROMISE_FIELD_NUMBER: _ClassVar[int]
    TIMEOUT_FIELD_NUMBER: _ClassVar[int]
    WORLD_NAME_FIELD_NUMBER: _ClassVar[int]
    target_id: str
    expression: str
    return_by_value: bool
    await_promise: bool
    timeout: _duration_pb2.Duration
    world_name: str
    def __init__(self, target_id: _Optional[str] = ..., expression: _Optional[str] = ..., return_by_value: _Optional[bool] = ..., await_promise: _Optional[bool] = ..., timeout: _Optional[_Union[datetime.timedelta, _duration_pb2.Duration, _Mapping]] = ..., world_name: _Optional[str] = ...) -> None: ...

class EvaluateResponse(_message.Message):
    __slots__ = ("value", "object_id", "thrown", "exception_text", "exception_stack", "partial_error")
    VALUE_FIELD_NUMBER: _ClassVar[int]
    OBJECT_ID_FIELD_NUMBER: _ClassVar[int]
    THROWN_FIELD_NUMBER: _ClassVar[int]
    EXCEPTION_TEXT_FIELD_NUMBER: _ClassVar[int]
    EXCEPTION_STACK_FIELD_NUMBER: _ClassVar[int]
    PARTIAL_ERROR_FIELD_NUMBER: _ClassVar[int]
    value: _struct_pb2.Value
    object_id: str
    thrown: bool
    exception_text: str
    exception_stack: _containers.RepeatedScalarFieldContainer[str]
    partial_error: _common_pb2.AgentError
    def __init__(self, value: _Optional[_Union[_struct_pb2.Value, _Mapping]] = ..., object_id: _Optional[str] = ..., thrown: _Optional[bool] = ..., exception_text: _Optional[str] = ..., exception_stack: _Optional[_Iterable[str]] = ..., partial_error: _Optional[_Union[_common_pb2.AgentError, _Mapping]] = ...) -> None: ...

class QuerySelectorRequest(_message.Message):
    __slots__ = ("target_id", "selector", "main_frame_only")
    TARGET_ID_FIELD_NUMBER: _ClassVar[int]
    SELECTOR_FIELD_NUMBER: _ClassVar[int]
    MAIN_FRAME_ONLY_FIELD_NUMBER: _ClassVar[int]
    target_id: str
    selector: str
    main_frame_only: bool
    def __init__(self, target_id: _Optional[str] = ..., selector: _Optional[str] = ..., main_frame_only: _Optional[bool] = ...) -> None: ...

class QuerySelectorResponse(_message.Message):
    __slots__ = ("matched", "node_id", "backend_node_id", "outer_html_excerpt", "attributes", "inner_text_excerpt")
    MATCHED_FIELD_NUMBER: _ClassVar[int]
    NODE_ID_FIELD_NUMBER: _ClassVar[int]
    BACKEND_NODE_ID_FIELD_NUMBER: _ClassVar[int]
    OUTER_HTML_EXCERPT_FIELD_NUMBER: _ClassVar[int]
    ATTRIBUTES_FIELD_NUMBER: _ClassVar[int]
    INNER_TEXT_EXCERPT_FIELD_NUMBER: _ClassVar[int]
    matched: bool
    node_id: str
    backend_node_id: str
    outer_html_excerpt: str
    attributes: _struct_pb2.Struct
    inner_text_excerpt: str
    def __init__(self, matched: _Optional[bool] = ..., node_id: _Optional[str] = ..., backend_node_id: _Optional[str] = ..., outer_html_excerpt: _Optional[str] = ..., attributes: _Optional[_Union[_struct_pb2.Struct, _Mapping]] = ..., inner_text_excerpt: _Optional[str] = ...) -> None: ...

class ConsoleStreamRequest(_message.Message):
    __slots__ = ("target_id", "max_duration", "level_filter")
    TARGET_ID_FIELD_NUMBER: _ClassVar[int]
    MAX_DURATION_FIELD_NUMBER: _ClassVar[int]
    LEVEL_FILTER_FIELD_NUMBER: _ClassVar[int]
    target_id: str
    max_duration: _duration_pb2.Duration
    level_filter: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, target_id: _Optional[str] = ..., max_duration: _Optional[_Union[datetime.timedelta, _duration_pb2.Duration, _Mapping]] = ..., level_filter: _Optional[_Iterable[str]] = ...) -> None: ...

class ConsoleMessage(_message.Message):
    __slots__ = ("timestamp", "level", "text", "args", "source_url", "line", "column", "stack")
    TIMESTAMP_FIELD_NUMBER: _ClassVar[int]
    LEVEL_FIELD_NUMBER: _ClassVar[int]
    TEXT_FIELD_NUMBER: _ClassVar[int]
    ARGS_FIELD_NUMBER: _ClassVar[int]
    SOURCE_URL_FIELD_NUMBER: _ClassVar[int]
    LINE_FIELD_NUMBER: _ClassVar[int]
    COLUMN_FIELD_NUMBER: _ClassVar[int]
    STACK_FIELD_NUMBER: _ClassVar[int]
    timestamp: _timestamp_pb2.Timestamp
    level: str
    text: str
    args: _containers.RepeatedCompositeFieldContainer[_struct_pb2.Value]
    source_url: str
    line: int
    column: int
    stack: _containers.RepeatedCompositeFieldContainer[StackFrame]
    def __init__(self, timestamp: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., level: _Optional[str] = ..., text: _Optional[str] = ..., args: _Optional[_Iterable[_Union[_struct_pb2.Value, _Mapping]]] = ..., source_url: _Optional[str] = ..., line: _Optional[int] = ..., column: _Optional[int] = ..., stack: _Optional[_Iterable[_Union[StackFrame, _Mapping]]] = ...) -> None: ...

class StackFrame(_message.Message):
    __slots__ = ("function_name", "url", "line", "column")
    FUNCTION_NAME_FIELD_NUMBER: _ClassVar[int]
    URL_FIELD_NUMBER: _ClassVar[int]
    LINE_FIELD_NUMBER: _ClassVar[int]
    COLUMN_FIELD_NUMBER: _ClassVar[int]
    function_name: str
    url: str
    line: int
    column: int
    def __init__(self, function_name: _Optional[str] = ..., url: _Optional[str] = ..., line: _Optional[int] = ..., column: _Optional[int] = ...) -> None: ...
