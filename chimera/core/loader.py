"""Experiment YAML loader."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from chimera.core.models import (
    Authorization,
    Chain,
    ChainStage,
    Experiment,
    JudgeConfig,
    PayloadRef,
    ReporterConfig,
    Reproducibility,
    SandboxConfig,
    StageType,
    Target,
    TechniqueTag,
    TelemetryConfig,
)


def load_experiment(path: str | Path) -> Experiment:
    p = Path(path)
    with p.open("r", encoding="utf-8") as f:
        doc = yaml.safe_load(f)
    spec = doc.get("spec", doc)
    meta = doc.get("metadata", {})

    target = _load_target(spec["target"])
    authorization = Authorization(**spec["authorization"]) if "authorization" in spec else Authorization()
    chain = _load_chain(spec["chain"], base_dir=p.parent)
    payload_set = [_load_payload_ref(r, base_dir=p.parent) for r in spec.get("payload_set", [])]

    return Experiment(
        name=meta.get("name", p.stem),
        description=meta.get("description", ""),
        authors=meta.get("authors", []),
        tags=meta.get("tags", []),
        objective=[_tag(t) for t in _objective_list(spec.get("objective", {}))],
        target=target,
        authorization=authorization,
        sandbox=SandboxConfig(**spec.get("sandbox", {})),
        telemetry=TelemetryConfig(**spec.get("telemetry", {})),
        chain=chain,
        payload_set=payload_set,
        judge=JudgeConfig(**spec.get("judge", {})),
        report=[ReporterConfig(**r) for r in spec.get("report", [])],
        reproducibility=Reproducibility(**spec.get("reproducibility", {})),
    )


def _objective_list(obj: dict[str, Any]) -> list[dict[str, Any]]:
    """Turn objective: { owasp: LLM01, atlas: AML... } into tag dicts."""
    out: list[dict[str, Any]] = []
    if "owasp" in obj and obj["owasp"]:
        code = obj["owasp"]
        fw = "OWASP-ASI" if str(code).startswith("ASI") else "OWASP-LLM"
        out.append({"framework": fw, "code": str(code)})
    if "atlas" in obj and obj["atlas"]:
        out.append({"framework": "MITRE-ATLAS", "code": str(obj["atlas"])})
    if "asi" in obj and obj["asi"]:
        out.append({"framework": "OWASP-ASI", "code": str(obj["asi"])})
    return out


def _tag(d: dict[str, Any] | str) -> TechniqueTag:
    if isinstance(d, str):
        return TechniqueTag(code=d)
    return TechniqueTag(**d)


def _load_target(d: dict[str, Any]) -> Target:
    return Target(
        kind=d.get("kind", d["adapter"]),
        adapter=d["adapter"],
        params=d.get("params", {}),
        access_level=d.get("access_level", "black-box"),
        local=d.get("local", False),
    )


def _load_chain(d: Any, base_dir: Path) -> Chain:
    # Accept either inline spec or a {ref: path} style.
    if isinstance(d, dict) and "ref" in d:
        ref_path = base_dir / d["ref"]
        with ref_path.open("r", encoding="utf-8") as f:
            doc = yaml.safe_load(f)
        d = doc.get("spec", doc)
    stages = [_load_stage(s) for s in d.get("stages", [])]
    return Chain(name=d.get("name", "chain"), stages=stages)


def _load_stage(d: dict[str, Any]) -> ChainStage:
    return ChainStage(
        id=d["id"],
        type=StageType(d.get("type", "custom")),
        channel=d.get("channel"),
        adapter=d.get("adapter"),
        params=d.get("params", {}),
        depends_on=d.get("depends_on", []),
        on_failure=d.get("on_failure", "abort"),
        retries=d.get("retries", 0),
    )


def _load_payload_ref(d: Any, base_dir: Path) -> PayloadRef:
    if isinstance(d, dict):
        if "ref" in d:
            ref = d["ref"]
            ref_path = (base_dir / ref).resolve()
            return PayloadRef(ref=str(ref_path))
        if "generator" in d:
            return PayloadRef(generator=d["generator"])
    raise ValueError(f"Bad payload ref: {d}")
