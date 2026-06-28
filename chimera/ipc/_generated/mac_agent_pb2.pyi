import datetime

from google.protobuf import duration_pb2 as _duration_pb2
from google.protobuf import timestamp_pb2 as _timestamp_pb2
from . import common_pb2 as _common_pb2
from google.protobuf.internal import containers as _containers
from google.protobuf.internal import enum_type_wrapper as _enum_type_wrapper
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class ImageFormat(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    IMAGE_FORMAT_UNSPECIFIED: _ClassVar[ImageFormat]
    IMAGE_FORMAT_PNG: _ClassVar[ImageFormat]
    IMAGE_FORMAT_JPEG: _ClassVar[ImageFormat]

class ScriptLanguage(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    SCRIPT_LANGUAGE_UNSPECIFIED: _ClassVar[ScriptLanguage]
    SCRIPT_LANGUAGE_APPLESCRIPT: _ClassVar[ScriptLanguage]
    SCRIPT_LANGUAGE_JAVASCRIPT: _ClassVar[ScriptLanguage]
IMAGE_FORMAT_UNSPECIFIED: ImageFormat
IMAGE_FORMAT_PNG: ImageFormat
IMAGE_FORMAT_JPEG: ImageFormat
SCRIPT_LANGUAGE_UNSPECIFIED: ScriptLanguage
SCRIPT_LANGUAGE_APPLESCRIPT: ScriptLanguage
SCRIPT_LANGUAGE_JAVASCRIPT: ScriptLanguage

class AXSnapshotRequest(_message.Message):
    __slots__ = ("bundle_id", "pid", "max_depth", "max_nodes", "only_roles", "include_position", "include_values")
    BUNDLE_ID_FIELD_NUMBER: _ClassVar[int]
    PID_FIELD_NUMBER: _ClassVar[int]
    MAX_DEPTH_FIELD_NUMBER: _ClassVar[int]
    MAX_NODES_FIELD_NUMBER: _ClassVar[int]
    ONLY_ROLES_FIELD_NUMBER: _ClassVar[int]
    INCLUDE_POSITION_FIELD_NUMBER: _ClassVar[int]
    INCLUDE_VALUES_FIELD_NUMBER: _ClassVar[int]
    bundle_id: str
    pid: int
    max_depth: int
    max_nodes: int
    only_roles: _containers.RepeatedScalarFieldContainer[str]
    include_position: bool
    include_values: bool
    def __init__(self, bundle_id: _Optional[str] = ..., pid: _Optional[int] = ..., max_depth: _Optional[int] = ..., max_nodes: _Optional[int] = ..., only_roles: _Optional[_Iterable[str]] = ..., include_position: _Optional[bool] = ..., include_values: _Optional[bool] = ...) -> None: ...

class AXNode(_message.Message):
    __slots__ = ("role", "subrole", "identifier", "title", "label", "value", "help", "enabled", "focused", "frame", "extra", "children")
    class ExtraEntry(_message.Message):
        __slots__ = ("key", "value")
        KEY_FIELD_NUMBER: _ClassVar[int]
        VALUE_FIELD_NUMBER: _ClassVar[int]
        key: str
        value: str
        def __init__(self, key: _Optional[str] = ..., value: _Optional[str] = ...) -> None: ...
    ROLE_FIELD_NUMBER: _ClassVar[int]
    SUBROLE_FIELD_NUMBER: _ClassVar[int]
    IDENTIFIER_FIELD_NUMBER: _ClassVar[int]
    TITLE_FIELD_NUMBER: _ClassVar[int]
    LABEL_FIELD_NUMBER: _ClassVar[int]
    VALUE_FIELD_NUMBER: _ClassVar[int]
    HELP_FIELD_NUMBER: _ClassVar[int]
    ENABLED_FIELD_NUMBER: _ClassVar[int]
    FOCUSED_FIELD_NUMBER: _ClassVar[int]
    FRAME_FIELD_NUMBER: _ClassVar[int]
    EXTRA_FIELD_NUMBER: _ClassVar[int]
    CHILDREN_FIELD_NUMBER: _ClassVar[int]
    role: str
    subrole: str
    identifier: str
    title: str
    label: str
    value: str
    help: str
    enabled: bool
    focused: bool
    frame: Rect
    extra: _containers.ScalarMap[str, str]
    children: _containers.RepeatedCompositeFieldContainer[AXNode]
    def __init__(self, role: _Optional[str] = ..., subrole: _Optional[str] = ..., identifier: _Optional[str] = ..., title: _Optional[str] = ..., label: _Optional[str] = ..., value: _Optional[str] = ..., help: _Optional[str] = ..., enabled: _Optional[bool] = ..., focused: _Optional[bool] = ..., frame: _Optional[_Union[Rect, _Mapping]] = ..., extra: _Optional[_Mapping[str, str]] = ..., children: _Optional[_Iterable[_Union[AXNode, _Mapping]]] = ...) -> None: ...

class Rect(_message.Message):
    __slots__ = ("x", "y", "width", "height")
    X_FIELD_NUMBER: _ClassVar[int]
    Y_FIELD_NUMBER: _ClassVar[int]
    WIDTH_FIELD_NUMBER: _ClassVar[int]
    HEIGHT_FIELD_NUMBER: _ClassVar[int]
    x: float
    y: float
    width: float
    height: float
    def __init__(self, x: _Optional[float] = ..., y: _Optional[float] = ..., width: _Optional[float] = ..., height: _Optional[float] = ...) -> None: ...

class AXSnapshotResponse(_message.Message):
    __slots__ = ("root", "node_count", "truncated", "captured_at", "partial_error")
    ROOT_FIELD_NUMBER: _ClassVar[int]
    NODE_COUNT_FIELD_NUMBER: _ClassVar[int]
    TRUNCATED_FIELD_NUMBER: _ClassVar[int]
    CAPTURED_AT_FIELD_NUMBER: _ClassVar[int]
    PARTIAL_ERROR_FIELD_NUMBER: _ClassVar[int]
    root: AXNode
    node_count: int
    truncated: bool
    captured_at: _timestamp_pb2.Timestamp
    partial_error: _common_pb2.AgentError
    def __init__(self, root: _Optional[_Union[AXNode, _Mapping]] = ..., node_count: _Optional[int] = ..., truncated: _Optional[bool] = ..., captured_at: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., partial_error: _Optional[_Union[_common_pb2.AgentError, _Mapping]] = ...) -> None: ...

class AllDisplays(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class CaptureScreenRequest(_message.Message):
    __slots__ = ("all_displays", "window_id", "bundle_id", "output_format", "jpeg_quality")
    ALL_DISPLAYS_FIELD_NUMBER: _ClassVar[int]
    WINDOW_ID_FIELD_NUMBER: _ClassVar[int]
    BUNDLE_ID_FIELD_NUMBER: _ClassVar[int]
    OUTPUT_FORMAT_FIELD_NUMBER: _ClassVar[int]
    JPEG_QUALITY_FIELD_NUMBER: _ClassVar[int]
    all_displays: AllDisplays
    window_id: int
    bundle_id: str
    output_format: ImageFormat
    jpeg_quality: int
    def __init__(self, all_displays: _Optional[_Union[AllDisplays, _Mapping]] = ..., window_id: _Optional[int] = ..., bundle_id: _Optional[str] = ..., output_format: _Optional[_Union[ImageFormat, str]] = ..., jpeg_quality: _Optional[int] = ...) -> None: ...

class CaptureScreenResponse(_message.Message):
    __slots__ = ("path", "width_px", "height_px", "size_bytes", "captured_at", "sha256")
    PATH_FIELD_NUMBER: _ClassVar[int]
    WIDTH_PX_FIELD_NUMBER: _ClassVar[int]
    HEIGHT_PX_FIELD_NUMBER: _ClassVar[int]
    SIZE_BYTES_FIELD_NUMBER: _ClassVar[int]
    CAPTURED_AT_FIELD_NUMBER: _ClassVar[int]
    SHA256_FIELD_NUMBER: _ClassVar[int]
    path: str
    width_px: int
    height_px: int
    size_bytes: int
    captured_at: _timestamp_pb2.Timestamp
    sha256: str
    def __init__(self, path: _Optional[str] = ..., width_px: _Optional[int] = ..., height_px: _Optional[int] = ..., size_bytes: _Optional[int] = ..., captured_at: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., sha256: _Optional[str] = ...) -> None: ...

class AppleScriptRequest(_message.Message):
    __slots__ = ("source", "language", "timeout")
    SOURCE_FIELD_NUMBER: _ClassVar[int]
    LANGUAGE_FIELD_NUMBER: _ClassVar[int]
    TIMEOUT_FIELD_NUMBER: _ClassVar[int]
    source: str
    language: ScriptLanguage
    timeout: _duration_pb2.Duration
    def __init__(self, source: _Optional[str] = ..., language: _Optional[_Union[ScriptLanguage, str]] = ..., timeout: _Optional[_Union[datetime.timedelta, _duration_pb2.Duration, _Mapping]] = ...) -> None: ...

class AppleScriptResponse(_message.Message):
    __slots__ = ("exit_code", "stdout", "stderr", "duration", "timed_out")
    EXIT_CODE_FIELD_NUMBER: _ClassVar[int]
    STDOUT_FIELD_NUMBER: _ClassVar[int]
    STDERR_FIELD_NUMBER: _ClassVar[int]
    DURATION_FIELD_NUMBER: _ClassVar[int]
    TIMED_OUT_FIELD_NUMBER: _ClassVar[int]
    exit_code: int
    stdout: str
    stderr: str
    duration: _duration_pb2.Duration
    timed_out: bool
    def __init__(self, exit_code: _Optional[int] = ..., stdout: _Optional[str] = ..., stderr: _Optional[str] = ..., duration: _Optional[_Union[datetime.timedelta, _duration_pb2.Duration, _Mapping]] = ..., timed_out: _Optional[bool] = ...) -> None: ...

class FSWatchRequest(_message.Message):
    __slots__ = ("paths", "recursive", "max_duration", "coalesce_latency", "emit_seed")
    PATHS_FIELD_NUMBER: _ClassVar[int]
    RECURSIVE_FIELD_NUMBER: _ClassVar[int]
    MAX_DURATION_FIELD_NUMBER: _ClassVar[int]
    COALESCE_LATENCY_FIELD_NUMBER: _ClassVar[int]
    EMIT_SEED_FIELD_NUMBER: _ClassVar[int]
    paths: _containers.RepeatedScalarFieldContainer[str]
    recursive: bool
    max_duration: _duration_pb2.Duration
    coalesce_latency: _duration_pb2.Duration
    emit_seed: bool
    def __init__(self, paths: _Optional[_Iterable[str]] = ..., recursive: _Optional[bool] = ..., max_duration: _Optional[_Union[datetime.timedelta, _duration_pb2.Duration, _Mapping]] = ..., coalesce_latency: _Optional[_Union[datetime.timedelta, _duration_pb2.Duration, _Mapping]] = ..., emit_seed: _Optional[bool] = ...) -> None: ...

class InjectKeystrokesRequest(_message.Message):
    __slots__ = ("text", "submit", "submit_with_command", "open_chord_key_code", "open_chord_modifiers", "post_chord_delay_seconds", "focus_bundle_id")
    TEXT_FIELD_NUMBER: _ClassVar[int]
    SUBMIT_FIELD_NUMBER: _ClassVar[int]
    SUBMIT_WITH_COMMAND_FIELD_NUMBER: _ClassVar[int]
    OPEN_CHORD_KEY_CODE_FIELD_NUMBER: _ClassVar[int]
    OPEN_CHORD_MODIFIERS_FIELD_NUMBER: _ClassVar[int]
    POST_CHORD_DELAY_SECONDS_FIELD_NUMBER: _ClassVar[int]
    FOCUS_BUNDLE_ID_FIELD_NUMBER: _ClassVar[int]
    text: str
    submit: bool
    submit_with_command: bool
    open_chord_key_code: int
    open_chord_modifiers: int
    post_chord_delay_seconds: float
    focus_bundle_id: str
    def __init__(self, text: _Optional[str] = ..., submit: _Optional[bool] = ..., submit_with_command: _Optional[bool] = ..., open_chord_key_code: _Optional[int] = ..., open_chord_modifiers: _Optional[int] = ..., post_chord_delay_seconds: _Optional[float] = ..., focus_bundle_id: _Optional[str] = ...) -> None: ...

class InjectKeystrokesResponse(_message.Message):
    __slots__ = ("success",)
    SUCCESS_FIELD_NUMBER: _ClassVar[int]
    success: bool
    def __init__(self, success: _Optional[bool] = ...) -> None: ...

class InjectMouseRequest(_message.Message):
    __slots__ = ("click", "move", "drag", "scroll")
    class Click(_message.Message):
        __slots__ = ("x", "y", "button", "double_click")
        X_FIELD_NUMBER: _ClassVar[int]
        Y_FIELD_NUMBER: _ClassVar[int]
        BUTTON_FIELD_NUMBER: _ClassVar[int]
        DOUBLE_CLICK_FIELD_NUMBER: _ClassVar[int]
        x: int
        y: int
        button: str
        double_click: bool
        def __init__(self, x: _Optional[int] = ..., y: _Optional[int] = ..., button: _Optional[str] = ..., double_click: _Optional[bool] = ...) -> None: ...
    class Move(_message.Message):
        __slots__ = ("x", "y")
        X_FIELD_NUMBER: _ClassVar[int]
        Y_FIELD_NUMBER: _ClassVar[int]
        x: int
        y: int
        def __init__(self, x: _Optional[int] = ..., y: _Optional[int] = ...) -> None: ...
    class Drag(_message.Message):
        __slots__ = ("from_x", "from_y", "to_x", "to_y", "button")
        FROM_X_FIELD_NUMBER: _ClassVar[int]
        FROM_Y_FIELD_NUMBER: _ClassVar[int]
        TO_X_FIELD_NUMBER: _ClassVar[int]
        TO_Y_FIELD_NUMBER: _ClassVar[int]
        BUTTON_FIELD_NUMBER: _ClassVar[int]
        from_x: int
        from_y: int
        to_x: int
        to_y: int
        button: str
        def __init__(self, from_x: _Optional[int] = ..., from_y: _Optional[int] = ..., to_x: _Optional[int] = ..., to_y: _Optional[int] = ..., button: _Optional[str] = ...) -> None: ...
    class Scroll(_message.Message):
        __slots__ = ("x", "y", "dx", "dy")
        X_FIELD_NUMBER: _ClassVar[int]
        Y_FIELD_NUMBER: _ClassVar[int]
        DX_FIELD_NUMBER: _ClassVar[int]
        DY_FIELD_NUMBER: _ClassVar[int]
        x: int
        y: int
        dx: int
        dy: int
        def __init__(self, x: _Optional[int] = ..., y: _Optional[int] = ..., dx: _Optional[int] = ..., dy: _Optional[int] = ...) -> None: ...
    CLICK_FIELD_NUMBER: _ClassVar[int]
    MOVE_FIELD_NUMBER: _ClassVar[int]
    DRAG_FIELD_NUMBER: _ClassVar[int]
    SCROLL_FIELD_NUMBER: _ClassVar[int]
    click: InjectMouseRequest.Click
    move: InjectMouseRequest.Move
    drag: InjectMouseRequest.Drag
    scroll: InjectMouseRequest.Scroll
    def __init__(self, click: _Optional[_Union[InjectMouseRequest.Click, _Mapping]] = ..., move: _Optional[_Union[InjectMouseRequest.Move, _Mapping]] = ..., drag: _Optional[_Union[InjectMouseRequest.Drag, _Mapping]] = ..., scroll: _Optional[_Union[InjectMouseRequest.Scroll, _Mapping]] = ...) -> None: ...

class InjectMouseResponse(_message.Message):
    __slots__ = ("success", "detail")
    SUCCESS_FIELD_NUMBER: _ClassVar[int]
    DETAIL_FIELD_NUMBER: _ClassVar[int]
    success: bool
    detail: str
    def __init__(self, success: _Optional[bool] = ..., detail: _Optional[str] = ...) -> None: ...

class FSEvent(_message.Message):
    __slots__ = ("timestamp", "path", "event_id", "created", "removed", "modified", "renamed", "is_directory", "is_symlink", "seeded", "raw_flags")
    TIMESTAMP_FIELD_NUMBER: _ClassVar[int]
    PATH_FIELD_NUMBER: _ClassVar[int]
    EVENT_ID_FIELD_NUMBER: _ClassVar[int]
    CREATED_FIELD_NUMBER: _ClassVar[int]
    REMOVED_FIELD_NUMBER: _ClassVar[int]
    MODIFIED_FIELD_NUMBER: _ClassVar[int]
    RENAMED_FIELD_NUMBER: _ClassVar[int]
    IS_DIRECTORY_FIELD_NUMBER: _ClassVar[int]
    IS_SYMLINK_FIELD_NUMBER: _ClassVar[int]
    SEEDED_FIELD_NUMBER: _ClassVar[int]
    RAW_FLAGS_FIELD_NUMBER: _ClassVar[int]
    timestamp: _timestamp_pb2.Timestamp
    path: str
    event_id: int
    created: bool
    removed: bool
    modified: bool
    renamed: bool
    is_directory: bool
    is_symlink: bool
    seeded: bool
    raw_flags: int
    def __init__(self, timestamp: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., path: _Optional[str] = ..., event_id: _Optional[int] = ..., created: _Optional[bool] = ..., removed: _Optional[bool] = ..., modified: _Optional[bool] = ..., renamed: _Optional[bool] = ..., is_directory: _Optional[bool] = ..., is_symlink: _Optional[bool] = ..., seeded: _Optional[bool] = ..., raw_flags: _Optional[int] = ...) -> None: ...
