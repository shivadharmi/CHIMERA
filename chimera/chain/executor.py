"""Chain DAG executor.

Given a Chain (DAG of stages) + the current Experiment + a single Payload,
the executor runs each stage in topological order, captures per-stage
outputs, and makes them available to downstream stages via Jinja2 template
resolution (``{{ stage_id.output.* }}``).

Phase 2 upgrade (work item 1): the scheduler is now a full DAG runner with
fan-in, fan-out, and concurrent independent branches. Internally it uses an
anyio task group — each stage is a task that awaits per-dependency Events
and runs its blocking body in a worker thread. The public ``run()``
signature is unchanged: it is still synchronous and still returns a dict of
per-stage outputs keyed by stage id, in topological order.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any

import anyio
import networkx as nx
from jinja2 import Environment, StrictUndefined

from chimera.core.models import Chain, ChainStage, Experiment, Payload, StageType, TestCase
from chimera.core.protocols import (
    AssembledInjection,
    SandboxHandle,
    TraceBuilder,
)
from chimera.core.registry import Registry

log = logging.getLogger(__name__)


def _ts_iso(epoch_s: float) -> str:
    return datetime.fromtimestamp(epoch_s, tz=timezone.utc).isoformat()


class StageExecutionError(RuntimeError):
    pass


def _flatten(eg: BaseExceptionGroup) -> list[BaseException]:
    out: list[BaseException] = []
    for exc in eg.exceptions:
        if isinstance(exc, BaseExceptionGroup):
            out.extend(_flatten(exc))
        else:
            out.append(exc)
    return out


class ChainExecutor:
    def __init__(
        self,
        registry: Registry,
        *,
        sandbox: Any = None,
        sandbox_handle: SandboxHandle | None = None,
    ) -> None:
        self.registry = registry
        self.sandbox = sandbox
        self.sandbox_handle = sandbox_handle
        self.jinja = Environment(
            undefined=StrictUndefined, autoescape=False, trim_blocks=True
        )
        # Register custom Jinja filters used by Payload templates.
        from chimera.core import jinja_filters

        for name, fn in jinja_filters.FILTERS.items():
            self.jinja.filters[name] = fn

    # ------------------------------------------------------------------ render

    def _render_str(self, template: str, env: dict[str, Any]) -> str:
        return self.jinja.from_string(template).render(**env)

    def _render_dict(self, d: dict[str, Any], env: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for k, v in d.items():
            if isinstance(v, str):
                try:
                    out[k] = self._render_str(v, env)
                except Exception:
                    out[k] = v
            elif isinstance(v, dict):
                out[k] = self._render_dict(v, env)
            elif isinstance(v, list):
                out[k] = [self._render_dict(x, env) if isinstance(x, dict) else x for x in v]
            else:
                out[k] = v
        return out

    # ------------------------------------------------------------------ run

    def run(
        self,
        chain: Chain,
        experiment: Experiment,
        test_case: TestCase,
        trace_builder: TraceBuilder,
    ) -> dict[str, Any]:
        """Execute a chain for one TestCase.

        Returns a dict of per-stage outputs keyed by stage id, in
        topological order. Raises StageExecutionError when any stage with
        ``on_failure='abort'`` fails; siblings that were executing in
        parallel are cancelled as a result.
        """
        chain.validate_dag()

        g = nx.DiGraph()
        stage_by_id: dict[str, ChainStage] = {s.id: s for s in chain.stages}
        for s in chain.stages:
            g.add_node(s.id)
            for dep in s.depends_on:
                g.add_edge(dep, s.id)
        order: list[str] = list(nx.topological_sort(g))

        # Completion-time outputs (written as tasks finish). Rebuilt in
        # topological order before return.
        outputs: dict[str, dict[str, Any]] = {}
        span_records: dict[str, dict[str, Any]] = {}

        try:
            anyio.run(
                self._run_async,
                chain,
                experiment,
                test_case,
                trace_builder,
                order,
                stage_by_id,
                outputs,
                span_records,
            )
        except BaseExceptionGroup as eg:
            # anyio task groups wrap task exceptions in an ExceptionGroup.
            # Surface the first StageExecutionError to keep the public
            # contract unchanged from the Phase-0/1 sequential executor.
            flat = _flatten(eg)
            for exc in flat:
                if isinstance(exc, StageExecutionError):
                    raise exc
            raise

        # Emit chain-stage spans in topological order (deterministic even
        # though tasks completed in arbitrary wall-clock order).
        for sid in order:
            record = span_records.get(sid)
            if record is not None:
                trace_builder.add_span(record)

        # Return outputs in topological order.
        return {sid: outputs[sid] for sid in order if sid in outputs}

    # ------------------------------------------------------------------ async core

    async def _run_async(
        self,
        chain: Chain,
        experiment: Experiment,
        test_case: TestCase,
        trace_builder: TraceBuilder,
        order: list[str],
        stage_by_id: dict[str, ChainStage],
        outputs: dict[str, dict[str, Any]],
        span_records: dict[str, dict[str, Any]],
    ) -> None:
        events: dict[str, anyio.Event] = {sid: anyio.Event() for sid in order}
        output_lock = anyio.Lock()

        base_env: dict[str, Any] = {
            "payload": test_case.payload,
            "experiment": experiment,
            "target": experiment.target,
        }

        async def _stage_task(sid: str) -> None:
            stage = stage_by_id[sid]
            # Wait for every declared upstream to complete.
            for dep_id in stage.depends_on:
                await events[dep_id].wait()

            # Snapshot already-completed outputs for render env. Include
            # every stage completed so far (not only declared deps) to
            # preserve the Phase-0/1 executor semantics.
            async with output_lock:
                snapshot = dict(outputs)
            stage_views: dict[str, Any] = {
                dep_id: type(
                    "_Stage", (), {"output": type("_Out", (), dep_out)()}
                )()
                for dep_id, dep_out in snapshot.items()
            }
            render_env = {**base_env, **stage_views}
            resolved_params = self._render_dict(stage.params, render_env)

            t0 = time.time()
            try:
                output = await anyio.to_thread.run_sync(
                    self._run_stage,
                    stage,
                    resolved_params,
                    experiment,
                    test_case,
                    trace_builder,
                    abandon_on_cancel=True,
                )
            except Exception as exc:
                elapsed = time.time() - t0
                log.error("Stage '%s' failed: %s", sid, exc)
                if stage.on_failure == "abort":
                    async with output_lock:
                        span_records[sid] = self._build_stage_span(
                            sid, stage, t0, elapsed, error=str(exc)
                        )
                    raise StageExecutionError(f"Stage '{sid}' failed: {exc}") from exc
                output = {"error": str(exc)}

            elapsed = time.time() - t0
            async with output_lock:
                outputs[sid] = output
                span_records[sid] = self._build_stage_span(sid, stage, t0, elapsed)
            events[sid].set()

        async with anyio.create_task_group() as tg:
            for sid in order:
                tg.start_soon(_stage_task, sid)

    @staticmethod
    def _build_stage_span(
        sid: str,
        stage: ChainStage,
        t0: float,
        elapsed: float,
        *,
        error: str | None = None,
    ) -> dict[str, Any]:
        attrs: dict[str, Any] = {
            "stage.id": sid,
            "stage.type": stage.type.value,
            "stage.adapter": stage.adapter,
            "stage.channel": stage.channel,
            "duration_seconds": elapsed,
        }
        if error is not None:
            attrs["stage.error"] = error
        return {
            "span_id": f"stage:{sid}",
            "name": f"chain-stage:{sid}",
            "kind": "adapter" if stage.type == StageType.EXECUTION else "channel",
            "start_time": _ts_iso(t0),
            "end_time": _ts_iso(t0 + elapsed),
            "attributes": attrs,
        }

    # ------------------------------------------------------------------ per-stage

    def _run_stage(
        self,
        stage: Any,
        params: dict[str, Any],
        experiment: Experiment,
        test_case: TestCase,
        trace_builder: TraceBuilder,
    ) -> dict[str, Any]:
        stype = stage.type
        if stype == StageType.INJECTION:
            return self._run_injection(stage, params, test_case.payload)
        if stype in (StageType.EXECUTION, StageType.EXFIL_VERIFICATION, StageType.DELIVERY):
            return self._run_adapter_stage(stage, params, experiment, trace_builder)
        if stype == StageType.CLEANUP:
            return self._run_cleanup(stage, params)
        if stype == StageType.CUSTOM:
            # Custom stages support three forms, checked in order:
            #   1. params["sandbox_cmd"] — run a shell command inside the
            #      active sandbox (Phase 1 engine-sandbox wiring).
            #   2. stage.adapter — delegate to an adapter.
            #   3. stage.channel — assemble via a channel.
            if params.get("sandbox_cmd"):
                return self._run_sandbox_command(stage, params)
            if stage.adapter:
                return self._run_adapter_stage(stage, params, experiment, trace_builder)
            if stage.channel:
                return self._run_injection(stage, params, test_case.payload)
            raise StageExecutionError(
                f"Custom stage '{stage.id}' has neither adapter, channel, nor sandbox_cmd"
            )
        raise StageExecutionError(f"Unknown stage type: {stype}")

    def _run_sandbox_command(
        self, stage: Any, params: dict[str, Any]
    ) -> dict[str, Any]:
        if self.sandbox is None or self.sandbox_handle is None:
            raise StageExecutionError(
                f"Stage '{stage.id}' requires a sandbox; "
                "set experiment.sandbox.runtime to 'docker' or 'gvisor'."
            )
        cmd = params["sandbox_cmd"]
        if isinstance(cmd, str):
            cmd = ["sh", "-c", cmd]
        env = params.get("sandbox_env")
        result = self.sandbox.run(self.sandbox_handle, cmd, env=env)
        return {
            "stdout": result.stdout,
            "stderr": result.stderr,
            "returncode": result.returncode,
            "duration_seconds": result.duration_seconds,
        }

    def _run_injection(
        self,
        stage: Any,
        params: dict[str, Any],
        payload: Payload,
    ) -> dict[str, Any]:
        if not stage.channel:
            raise StageExecutionError(f"Injection stage '{stage.id}' missing channel")
        channel = self.registry.get_channel(stage.channel)
        assembled: AssembledInjection = channel.assemble(payload, context=params)
        return {
            "assembled": assembled.rendered,
            "channel_kind": assembled.channel_kind,
            "artifacts": assembled.artifacts,
            "metadata": assembled.metadata,
        }

    def _run_adapter_stage(
        self,
        stage: Any,
        params: dict[str, Any],
        experiment: Experiment,
        trace_builder: TraceBuilder,
    ) -> dict[str, Any]:
        adapter_name = stage.adapter or experiment.target.adapter
        # Special alias: "target" means "use the experiment.target adapter".
        if adapter_name == "target":
            adapter_name = experiment.target.adapter
        adapter = self.registry.get_adapter(adapter_name)
        adapter.prepare(experiment.target, authorization_ok=self._authorized(experiment))
        try:
            # The execution stage receives the injected payload via params["input"].
            prompt = params.get("input") or params.get("prompt") or ""
            response = adapter.execute(
                prompt, trace_builder=trace_builder, stage_params=params
            )
            return {"response": response, "prompt": prompt}
        finally:
            adapter.teardown()

    def _run_cleanup(self, stage: Any, params: dict[str, Any]) -> dict[str, Any]:
        # No-op for walking skeleton; later phases will reset memory, clear files, etc.
        return {"cleanup": "noop"}

    def _authorized(self, experiment: Experiment) -> bool:
        a = experiment.authorization
        # Local targets need only account_owner_confirmed.
        if experiment.target.local:
            return a.account_owner_confirmed
        return a.account_owner_confirmed and a.dual_use_reviewed
