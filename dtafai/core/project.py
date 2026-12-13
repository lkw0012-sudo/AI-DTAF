"""Versioned, portable project document and deterministic workflow state machine."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
import json
import os
import re
from pathlib import Path
from uuid import uuid4

from dtafai.llm.providers import ProviderConfig
from .graph import STAGES, ORDER, ancestors, descendants


def now():
    return datetime.now(timezone.utc).isoformat()


class Status(str, Enum):
    NOT_READY = "NOT_READY"
    READY = "READY"
    RUNNING = "RUNNING"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    COMPLETE = "COMPLETE"
    STALE = "STALE"
    ERROR = "ERROR"
    DISABLED = "DISABLED"


@dataclass
class Artifact:
    artifact_id: str = ""
    framework_id: str = ""
    artifact_type: str = ""
    title: str = ""
    schema_version: int = 1
    generated_by: str = ""
    provider: str = ""
    model: str = ""
    upstream_artifact_ids: list[str] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)
    revision: int = 0
    payload: dict = field(default_factory=dict)
    created: str = ""
    updated: str = ""
    generation_method: str = ""
    upstream_revisions: dict = field(default_factory=dict)
    ai_generated: bool = False
    user_edited: bool = False
    reviewed: bool = False
    approved: bool = False
    stale_reasons: list[str] = field(default_factory=list)
    error: str = ""
    running: bool = False
    disabled: bool = False
    history: list[dict] = field(default_factory=list)

    @property
    def content(self):
        return self.payload


Output = Artifact  # Backward-compatible API; one canonical object, no copied content.


@dataclass
class Project:
    schema_version: int = 2
    application_version: str = "2.1.1"
    id: str = field(default_factory=lambda: uuid4().hex)
    name: str = "Untitled assessment"
    sector: str = ""
    problem: str = ""
    provider: ProviderConfig = field(default_factory=ProviderConfig)
    feasibility_method: str = "checklist"
    checklist: dict = field(default_factory=dict)
    dema: dict = field(default_factory=dict)
    demo: bool = False
    constraints: dict = field(default_factory=dict)
    audit: list[dict] = field(default_factory=list)
    outputs: dict[str, Output] = field(default_factory=lambda: {key: Output() for key in STAGES})

    def status(self, key):
        out = self.outputs[key]
        if out.disabled:
            return Status.DISABLED
        if out.running:
            return Status.RUNNING
        if out.error:
            return Status.ERROR
        if out.stale_reasons:
            return Status.STALE
        if out.revision:
            return Status.COMPLETE if out.approved else Status.NEEDS_REVIEW
        return Status.READY if self.can_run(key) else Status.NOT_READY

    def can_run(self, key):
        if self.outputs[key].disabled or self.outputs[key].running:
            return False
        if key == "inputs":
            return bool(self.sector.strip() and self.problem.strip())
        if not all(self.status(k) in {Status.COMPLETE, Status.NEEDS_REVIEW} for k in STAGES[key].dependencies):
            return False
        if any(self.outputs[k].metadata.get("checkpoint_required") and not self.outputs[k].approved for k in STAGES[key].dependencies):
            return False
        if key == "feasibility":
            if self.feasibility_method == "dema":
                return bool(self.dema.get("dataset") and self.dema.get("valid"))
            ids = [k for k, v in self.outputs["capabilities"].payload.get("priorities", {}).items() if v == "E"]
            return bool(ids) and all(self.checklist.get(k, {}).get("complete") for k in ids)
        return True

    def prerequisites(self, key):
        """Machine-readable failures with navigation targets; no network calls."""
        issues = []
        def add(stage, message): issues.append({"stage":stage,"message":message})
        if not self.sector.strip() or not self.problem.strip(): add("inputs","Enter a sector and problem statement.")
        for dep in STAGES[key].dependencies:
            if self.status(dep) not in {Status.COMPLETE,Status.NEEDS_REVIEW}:
                add(dep, f"{STAGES[dep].title}: {self.status(dep).value.replace('_',' ').lower()}; generate a current output.")
            elif self.outputs[dep].metadata.get("checkpoint_required") and not self.outputs[dep].approved:
                add(dep, f"Review and approve {STAGES[dep].title} before continuing.")
        if key == "feasibility":
            ids = [cid for cid,p in self.outputs["capabilities"].payload.get("priorities",{}).items() if p == "E"]
            if not ids: add("capabilities","Select at least one Essential capability.")
            if self.feasibility_method == "dema":
                if not self.dema.get("valid") or not self.dema.get("dataset"): add("feasibility","Import and validate a DEMA source workbook.")
            else:
                for cid in ids:
                    if not self.checklist.get(cid,{}).get("complete"): add("feasibility",f"Complete checklist answers for {cid}.")
        if self.outputs[key].disabled: add(key,"This stage is disabled.")
        return issues

    @property
    def current_artifact_refs(self):
        return {k:{"artifact_id":o.artifact_id,"revision":o.revision,"approved":o.approved} for k,o in self.outputs.items() if o.revision}

    def set_constraints(self, values):
        if values != self.constraints:
            self.audit.append({"event":"constraints_edited","timestamp":now(),"source":"USER","previous":deepcopy(self.constraints),"current":deepcopy(values)})
            self.constraints = deepcopy(values)
            self.invalidate("guide","Implementation constraints changed.",include_self=True)

    def invalidate(self, key, reason, include_self=False):
        for target in descendants(key) | ({key} if include_self else set()):
            out = self.outputs[target]
            if out.revision:
                if reason not in out.stale_reasons:
                    out.stale_reasons.append(reason)
                out.approved = False

    def publish(self, key, payload, method, *, edited=False, ai=False):
        if self.outputs[key].disabled:
            raise ValueError("This stage is disabled.")
        old = self.outputs[key]
        from .contracts import trace_records
        from .frameworks import STAGE_FRAMEWORK
        history = old.history + ([{k: v for k, v in asdict(old).items() if k not in {"history", "running"}}] if old.revision else [])
        provenance = payload.get("generation_config",{})
        metadata = {"trace_records":trace_records(self,key,payload), "validation_status":payload.get("validation_status","legacy_unvalidated"),
                    "prompt_version":"dtc-2.1", "schema_version":"artifact-1", "generation_attempt":provenance.get("attempt",""),
                    "review_warnings":payload.get("review_warnings",[]), "checkpoint_required":payload.get("validation_status") is not None and (ai or edited or key == "feasibility" or bool(payload.get("review_warnings")))}
        self.outputs[key] = Output(revision=old.revision + 1, payload=deepcopy(payload), created=old.created or now(), updated=now(),
                                   artifact_id=old.artifact_id or f"{self.id}:{key}",framework_id=STAGE_FRAMEWORK[key],artifact_type=key,title=STAGES[key].title,
                                   generated_by="USER" if edited else "AI" if ai else "DETERMINISTIC",provider=provenance.get("mode",""),model=provenance.get("model",""),
                                   upstream_artifact_ids=[self.outputs[a].artifact_id for a in ORDER if a in ancestors(key)],metadata=metadata,
                                   generation_method=method, upstream_revisions={k: self.outputs[k].revision for k in ancestors(key)},
                                   ai_generated=ai or (edited and old.ai_generated), user_edited=edited, reviewed=edited,
                                   history=history)
        if edited and any(self.status(k) not in {Status.COMPLETE, Status.NEEDS_REVIEW} for k in ancestors(key)):
            self.outputs[key].stale_reasons.append("Edited output still depends on outdated or missing upstream results.")
        self.audit.append({"event":"edited" if edited else "generated", "stage":key,"timestamp":now(),"source":self.outputs[key].generated_by,"previous_revision":old.revision,"revision":old.revision+1,"provider":self.outputs[key].provider,"model":self.outputs[key].model,"validation_status":metadata["validation_status"],"attempt":metadata["generation_attempt"]})
        self.invalidate(key, f"{STAGES[key].title} changed from revision {old.revision} → {old.revision + 1}.")

    def set_inputs(self, sector, problem):
        if not sector.strip() or not problem.strip():
            raise ValueError("Enter both a sector and a problem statement.")
        if (sector.strip(), problem.strip()) == (self.sector, self.problem) and self.outputs["inputs"].revision:
            return
        self.sector, self.problem = sector.strip(), problem.strip()
        self.publish("inputs", {"text": self.problem, "sector": self.sector}, "User input", edited=True)
        self.approve("inputs")

    def set_feasibility_method(self, method):
        if method not in {"checklist", "dema"}:
            raise ValueError("Unknown feasibility method.")
        if method != self.feasibility_method:
            self.feasibility_method = method
            self.invalidate("feasibility", "Feasibility method changed.", include_self=True)

    def approve(self, key):
        if self.status(key) not in {Status.NEEDS_REVIEW, Status.COMPLETE}:
            raise ValueError("Only current outputs can be approved. Refresh stale results first.")
        self.outputs[key].reviewed = self.outputs[key].approved = True
        self.outputs[key].updated = now()
        self.audit.append({"event":"approved","stage":key,"revision":self.outputs[key].revision,"timestamp":now(),"source":"USER"})

    def begin(self, key):
        if any(o.running for o in self.outputs.values()):
            raise ValueError("Another stage is already running.")
        issues = self.prerequisites(key)
        if issues or not self.can_run(key):
            raise ValueError("\n".join(i["message"] for i in issues) or "Complete current upstream outputs and required evidence first.")
        self.outputs[key].running = True
        self.outputs[key].error = ""

    def fail(self, key, message):
        self.audit.append({"event":"failed","stage":key,"timestamp":now(),"message":message})
        self.outputs[key].running = False
        self.outputs[key].error = message
        self.invalidate(key, f"{STAGES[key].title} failed to refresh.")

    def refresh_plan(self, key=None):
        targets = (descendants(key) | {key}) if key else set(STAGES)
        # Bring required missing/stale ancestors into the refresh, too.
        targets |= {a for t in list(targets) for a in ancestors(t)}
        return [k for k in ORDER if k in targets and k != "inputs" and
                self.status(k) in {Status.STALE, Status.ERROR, Status.NOT_READY, Status.READY}]

    def to_dict(self):
        result = asdict(self)
        result["provider"] = self.provider.to_dict()
        return result

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict) or data.get("schema_version") not in {1,2}:
            raise ValueError("Unsupported assessment format/version.")
        if set(data) - set(cls.__dataclass_fields__):
            raise ValueError("Unknown assessment fields.")
        value = deepcopy(data)
        value["provider"] = ProviderConfig.from_dict(value.get("provider", {}))
        raw = value.pop("outputs", {})
        if set(raw) != set(STAGES):
            raise ValueError("Assessment stage definitions are incomplete.")
        value["outputs"] = {k: Output(**v) for k, v in raw.items()}
        result = cls(**value)
        result.schema_version = 2
        if not isinstance(result.id, str) or not re.fullmatch(r"[0-9a-f]{32}", result.id):
            raise ValueError("Invalid assessment identifier.")
        if any(not isinstance(getattr(result, key), str) for key in ("name", "sector", "problem", "application_version")):
            raise ValueError("Invalid assessment text fields.")
        if not isinstance(result.checklist, dict) or not isinstance(result.dema, dict) or not isinstance(result.demo, bool):
            raise ValueError("Invalid assessment evidence structure.")
        if result.feasibility_method not in {"checklist", "dema"}:
            raise ValueError("Invalid feasibility method.")
        for k, out in result.outputs.items():
            if out.revision and not out.artifact_id:
                from .frameworks import STAGE_FRAMEWORK
                out.artifact_id = f"{result.id}:{k}"
                out.framework_id = STAGE_FRAMEWORK[k]
                out.artifact_type = k
                out.title = STAGES[k].title
                out.metadata = {"validation_status":"legacy_unvalidated","review_warnings":["Imported legacy artifact: record-level traceability was not captured at generation."]}
            if not isinstance(out.payload, dict) or not isinstance(out.revision, int) or out.revision < 0:
                raise ValueError("Invalid output structure.")
            if not isinstance(out.upstream_revisions, dict) or set(out.upstream_revisions) - ancestors(k):
                raise ValueError("Invalid output dependency revisions.")
            files = out.payload.get("files", {})
            if not isinstance(files, dict) or any(not isinstance(name, str) or not isinstance(content, str) for name, content in files.items()):
                raise ValueError("Invalid supporting artifact structure.")
            if not isinstance(out.stale_reasons, list) or any(not isinstance(reason, str) for reason in out.stale_reasons):
                raise ValueError("Invalid stale-result metadata.")
            if out.running:
                out.running = False
                out.error = "Execution was interrupted before this project was saved. Retry this stage."
            if out.revision and not out.stale_reasons and (set(out.upstream_revisions) != ancestors(k) or
                    any(result.outputs[a].revision != rev for a, rev in out.upstream_revisions.items())):
                result.invalidate(k, "Saved upstream revisions no longer match.", include_self=True)
        return result


def save_project(project: Project, path: Path):
    path = Path(path)
    temp = path.with_name(path.name + "." + uuid4().hex + ".tmp")
    try:
        with temp.open("w", encoding="utf-8") as stream:
            json.dump(project.to_dict(), stream, indent=2, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def load_project(path: Path):
    try:
        return Project.from_dict(json.loads(Path(path).read_text(encoding="utf-8-sig")))
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("The assessment file contains invalid project data.") from exc
