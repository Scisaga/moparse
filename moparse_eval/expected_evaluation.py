"""Read, compare, and reconcile one declared preserved Lite execution."""

from __future__ import annotations

import hashlib
import json
import multiprocessing
import tempfile
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from gzip import open as gzip_open
from math import fsum
from pathlib import Path
from typing import Any

from .expected_readback import declared_scope, markdown_observation, read_expected
from .expected_scoring import (
    LAYERS,
    LITE_DENOMINATORS,
    PROTOCOL,
    ScoreReadbackError,
    _layer,
    grade_expected,
)
from .native_readback import read_native_relations
from .packaging import inside, read_json, write_json
from .saved_native import read_saved_native
from .score_evidence import DEFAULT_PARAMETERS
from .score_requirements import audit_responsibilities, fix_responsibilities
from .trace_storage import read_score, share_evidence

PIPELINES = tuple(f"P{i:02}" for i in range(1, 9))
FINAL_GROUPS = tuple(f"{pipeline}-{variant}" for pipeline in ("P07", "P08") for variant in ("baseline", "current"))
ANALYSIS_WORKERS = 16
ROOT = Path(__file__).resolve().parent.parent
_FAILED_CANDIDATE = {"failed", "error"}


def native_observation(run: Path, case: dict[str, Any]) -> dict[str, Any]:
    source = inside(run, case["observation"])
    if not source.is_file():
        if case.get("status") not in _FAILED_CANDIDATE:
            raise ScoreReadbackError(f"missing recorded Native observation: {source}")
        return {"sample_id": case["sample_id"], "pipeline": case["pipeline"], "status": "failed",
                "pages": [], "relations": [], "candidate_source": str(source),
                "errors": [{"reason": "declared_candidate_not_produced"}]}
    try:
        observation = read_json(source)
    except (ValueError, OSError) as error:
        observation = {"sample_id": case["sample_id"], "pipeline": case["pipeline"], "status": "failed",
                       "pages": [], "relations": [],
                       "errors": [{"reason": "saved_observation_unreadable", "detail": str(error)}]}
    native_path = source.with_name("native.json")
    try:
        native = read_json(native_path) if native_path.is_file() else None
        exposed = read_saved_native(native, observation) if native is not None else observation
        observation, diagnostic = read_native_relations(exposed, native)
    except (ValueError, TypeError, KeyError, IndexError, OSError) as error:
        diagnostic = {"status": "readback_error", "reason": "native_readback_error",
                      "detail": str(error), "basis": "saved_observation"}
    if diagnostic["status"] == "readback_error":
        observation.setdefault("errors", []).append(diagnostic)
    observation["native_status"] = diagnostic["status"]
    observation["candidate_source"] = str(source)
    return observation



def quality_cases(run: dict[str, Any]) -> list[dict[str, Any]]:
    return [case for case in run["cases"] if case["phase"] == "measured" and case["suite"] == "quality800"]



def _service_inputs(root: Path, pipeline: str, *, current: bool = False) -> tuple[Path, dict[str, Any]]:
    if current:
        pointer = root if root.is_file() else root / "index.json"
        index = read_json(pointer)
        if index.get("state") != "active" or set(index.get("pipelines", {})) != set(PIPELINES):
            raise ValueError("current delivery must atomically select all eight pipelines")
        selected = index["pipelines"][pipeline]
        directory = Path(selected["run"]).resolve()
        if selected.get("software_id") != index.get("software_id"):
            raise ValueError("current delivery index mixes execution software")
    else:
        directory = root / pipeline.lower()
    run = read_json(directory / "run.json")
    if run.get("state") != "completed":
        raise ValueError("finish candidate processing before evaluating its saved output")
    if current and run.get("software", {}).get("software_id") != selected["software_id"]:
        raise ValueError("current delivery run differs from its activated software")
    return directory, run



def final_observation(source: Path, *, sample_id: str, pipeline: str, pages: list[int],
                      metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    if source.is_file():
        markdown = source.read_text(encoding="utf-8")
        observation = markdown_observation(markdown, sample_id=sample_id,
                                           pipeline=pipeline, pages=pages)
    else:
        if (metadata or {}).get("status") not in _FAILED_CANDIDATE:
            raise ScoreReadbackError(f"missing recorded delivered Markdown: {source}")
        observation = {"sample_id": sample_id, "pipeline": pipeline, "status": "failed",
                       "pages": [], "relations": [], "errors": [{"reason": "final_markdown_not_produced"}]}
    for key in ("timing", "resources"):
        observation[key] = (metadata or {}).get(key, {})
    return observation



def execution_costs(baseline: Path, session: dict[str, Any], service: dict[str, Any]) -> dict[str, Any]:
    """Copy recorded timing/resource evidence, never rerun a parser or infer cost."""
    from .reporting import native_performance, postprocessing_performance

    native: dict[str, list[dict[str, Any]]] = {pipeline: [] for pipeline in PIPELINES}
    for case in session["cases"]:
        source = inside(baseline, case["observation"])
        observation = read_json(source) if source.is_file() else {"status": "failed"}
        native[case["pipeline"]].append({**observation, **case})
    result: dict[str, Any] = {"native": {}, "final": {},
              "historical_native_conditions": session.get("measurement_conditions"),
              "policy": "recorded_native_and_postprocessing_costs_separate_no_new_end_to_end_sum"}
    for pipeline, cases in native.items():
        result["native"][pipeline] = {
            suite: native_performance([c for c in cases if c["suite"] == suite or c["phase"] != "measured"])
            for suite in ("quality800", "perf80")}
    for key, (_directory, _declared, run) in service.items():
        result["final"][key] = {
            "run": str(_directory.resolve()),
            "software_id": run["software"]["software_id"], "execution_environment": run.get("execution_environment"),
            "measurement_notes": run.get("measurement_notes"),
            "quality800": postprocessing_performance(run["cases"], "quality800"),
            "perf80": postprocessing_performance(run["cases"], "perf80"),
            "warmup": [{k: case.get(k) for k in ("case_id", "sample_id", "input_pages", "timing", "resources", "status")}
                       for case in run["cases"] if case["phase"] == "warmup"]}
    return result



def _write_compact_score(destination: Path, score: dict[str, Any]) -> None:
    """Stream a complete trace before atomically replacing its destination."""
    from contextlib import nullcontext
    from gzip import GzipFile
    from io import TextIOWrapper

    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=destination.parent,
                                         prefix=destination.name + ".", suffix=".part", delete=False) as stream:
            partial = Path(stream.name)
            if destination.suffix == '.gz':
                compressed = GzipFile(filename='', fileobj=stream.buffer, mode='wb', compresslevel=3, mtime=0)
                writer = TextIOWrapper(compressed, encoding='utf-8')
            elif destination.suffix == '.xz':
                from lzma import LZMAFile

                writer = TextIOWrapper(LZMAFile(stream.buffer, mode='wb', preset=3), encoding='utf-8')
            else:
                writer = nullcontext(stream)
            with writer as output:
                json.dump(share_evidence(score), output, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
                output.write("\n")
        partial.replace(destination)
    finally:
        if partial is not None:
            partial.unlink(missing_ok=True)



def _trace_sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()



def saved_inputs(run, expected_root):
    """Bind the original paired executions, observation paths and selection."""
    session = read_json(run / "run.json")
    dataset = Path(session["dataset"]).resolve()
    manifest_path = dataset / "manifest.json"
    manifest = read_json(manifest_path)
    samples = {sample["id"]: sample for sample in manifest["samples"]}
    if len(samples) != len(manifest["samples"]):
        raise ValueError("duplicate declared sample identity")
    declared = set(manifest["suites"]["lite"])
    cases = quality_cases(session)
    groups = {}
    for pipeline in PIPELINES:
        selected = {item["sample_id"]: item for item in cases if item["pipeline"] == pipeline}
        if set(selected) != declared or len(selected) != sum(item["pipeline"] == pipeline for item in cases):
            raise ValueError(f"{pipeline} does not cover the original Lite selection once")
        groups[pipeline] = (run, selected)
    for group in FINAL_GROUPS:
        pipeline, variant = group.split("-")
        directory, execution = _service_inputs(run / "service" / variant, pipeline)
        if (Path(execution["baseline_run"]).resolve() != run or Path(execution["dataset"]).resolve() != dataset
                or execution["native_pipeline"]["pipeline"] != pipeline):
            raise ValueError(f"{group} identifies another source execution")
        delivered = quality_cases(execution)
        selected = {item["sample_id"]: {**item, "pipeline": pipeline} for item in delivered}
        if set(selected) != declared or len(selected) != len(delivered):
            raise ValueError(f"{group} does not cover the original Lite selection once")
        for sample_id, case in selected.items():
            observation = groups[pipeline][1][sample_id]["observation"]
            if case["baseline_observation_source"] != observation:
                raise ValueError(f"{group}/{sample_id} has a different Native input")
        groups[group] = (directory, selected)
    for pipeline in ("P07", "P08"):
        old, current = (groups[f"{pipeline}-{name}"][0] for name in ("baseline", "current"))
        versions = [read_json(root / "run.json")["software"]["software_id"] for root in (old, current)]
        if old.resolve() == current.resolve() or len(set(versions)) != 2:
            raise ValueError(f"{pipeline} requires two recorded delivery generations")
    return ({key: samples[key] for key in sorted(declared)}, groups, manifest_path)


def _candidate_file(directory, case, *, final):
    observation = inside(directory, case["observation"])
    if final:
        return inside(directory, case.get("final_markdown") or
                      str(Path(case["observation"]).with_name("final.md")))
    return observation


def frozen_inputs(run, expected_root, samples, groups, manifest):
    """Hash only the text, declarations and observations admitted to scoring."""
    paths = {run / "run.json", run / "maintenance.json", manifest}
    for sample in samples.values():
        path, _ = declared_scope(sample, expected_root)
        paths.update((path, path.parent / "manifest.json"))
    for group, (directory, cases) in groups.items():
        paths.add(directory / "run.json")
        for case in cases.values():
            path = _candidate_file(directory, case, final=group in FINAL_GROUPS)
            paths.add(path)
            if group in PIPELINES:
                paths.add(path.with_name("native.json"))
    return {str(path): _trace_sha256(path) if path.is_file() else None for path in sorted(paths)}


def _score_sample(task):
    sample, expected_root, group_cases, output, checklist = task
    expected = read_expected(sample, expected_root)
    reference = fix_responsibilities(expected)
    if reference["source_readback"]:
        raise ValueError(f"{sample['id']} has unread Expected responsibilities: {reference['source_readback']}")
    if checklist is not None:
        audit = audit_responsibilities(reference, checklist)
        if any(audit[key] for key in ("missing", "new", "rebound")) or not audit["denominators_match"]:
            raise ValueError(f"{sample['id']} differs from the fixed responsibilities: {audit}")
    records = []
    for group, directory, case in group_cases:
        source = _candidate_file(directory, case, final=group in FINAL_GROUPS)
        for attempt in range(2):
            try:
                if group in FINAL_GROUPS:
                    observation = final_observation(source, sample_id=sample["id"], pipeline=case["pipeline"],
                        pages=list(range(1, len(sample["source_pages"]) + 1)), metadata=case)
                else:
                    observation = native_observation(directory, case)
                score = grade_expected(expected, observation, reference=reference)
                break
            except Exception as error:
                if attempt:
                    raise RuntimeError(f"failed to score {group}/{sample['id']} after two attempts: {error}") from error
                print(json.dumps({"retry": [group, sample["id"]], "error": str(error)}, ensure_ascii=False), flush=True)
        score["group"] = group
        score["candidate_source"] = str(source)
        if group in PIPELINES:
            score["native_source"] = str(source.with_name("native.json"))
        relative = Path("items") / group / (sample["id"] + ".json.gz")
        path = output / relative
        _write_compact_score(path, score)
        records.append({"group": group, "sample_id": sample["id"], "document_id": reference["document_id"],
                        "family_id": reference["family_id"], "path": str(relative), "sha256": _trace_sha256(path),
                        "layers": score["layers"], "score": score["score"], "status": score["status"],
                        "software_readback": len(score["software_readback"])})
    return records


def combine_layers(records):
    combined = {}
    for name in LAYERS:
        layers = [record["layers"][name] for record in records]
        denominator = sum(layer["denominator"] for layer in layers)
        if name == "T":
            changes = Counter()
            for layer in layers:
                changes.update(layer["edits"])
            count = denominator - sum(changes.values())
            extra = {"edits": dict(changes)}
        else:
            count = fsum(layer["numerator"] for layer in layers)
            credits = Counter()
            for layer in layers:
                credits.update(layer["credit_counts"])
            extra = {"credit_counts": dict(credits)}
        numerator = max(0, count)
        combined[name] = {"denominator": denominator, "numerator": numerator,
                          "score": 100 * numerator / denominator if denominator else None, **extra}
    values = [layer["score"] for layer in combined.values()]
    return {"layers": combined, "score": fsum(values) / 3 if None not in values else None}


def reconcile_scores(index_path):
    """Recompute the index from its one saved set of per-item traces."""
    index = read_json(index_path)
    if index["protocol"] != PROTOCOL or index["parameters"] != DEFAULT_PARAMETERS.manifest():
        raise ValueError("score index differs from the continuous scoring contract")
    grouped = defaultdict(list)
    identities = {}
    cases = set()
    for record in index["records"]:
        group, sample = record["group"], record["sample_id"]
        if (group, sample) in cases:
            raise ValueError(f"duplicate scored output: {group}/{sample}")
        cases.add((group, sample))
        grouped[group].append(record)
        path = inside(index_path.parent, record["path"])
        if _trace_sha256(path) != record["sha256"]:
            raise ValueError(f"trace bytes differ from index: {path}")
        trace = read_score(path)
        if (trace["group"], trace["sample_id"], trace["status"], trace["layers"]) != (
                record["group"], record["sample_id"], record["status"], record["layers"]):
            raise ValueError(f"trace totals differ from index: {path}")
        if (record["software_readback"] or trace["software_readback"] or trace["source_diagnostics"]
                or trace["protocol"] != PROTOCOL["id"]):
            raise ValueError(f"invalid software or readback status in {path}")
        responsibilities = {(row["layer"], row["id"], row["weight"]) for row in trace["outcomes"]
                            if row["role"] != "candidate_insertion"}
        if identities.setdefault(sample, responsibilities) != responsibilities:
            raise ValueError(f"responsibilities differ by group: {sample}")

        for name in LAYERS:
            layer = record["layers"][name]
            rows = [row for row in trace["outcomes"] if row["layer"] == name]
            calculated = _layer(rows, name, layer["denominator"])
            if layer != calculated:
                raise ValueError(f"item totals differ for {name}: {path}")
        layer_scores = [layer["score"] for layer in trace["layers"].values()]
        score = fsum(layer_scores) / len(LAYERS) if None not in layer_scores else None
        if trace["score"] != score or record["score"] != score:
            raise ValueError(f"three-layer total differs from the score ledger: {path}")
    if "groups" in index and {group: combine_layers(values) for group, values in grouped.items()} != index["groups"]:
        raise ValueError("group totals differ from the trace index")
    if index.get("state") == "complete":
        inventory = {row["sample_id"] for row in grouped[PIPELINES[0]]}
        if (set(grouped) != set(PIPELINES + FINAL_GROUPS) or len(inventory) != index["declared_samples"]
                or len(inventory) != 173
                or any({row["sample_id"] for row in rows} != inventory for rows in grouped.values())
                or any({name: layer["denominator"] for name, layer in total["layers"].items()} != LITE_DENOMINATORS
                       for total in index["groups"].values())):
            raise ValueError("the saved-output groups do not share one complete selection")
    return index


def evaluate_saved(run, output, *, expected_root, freeze=None, selections=()):
    """The same scorer handles named calibration outputs and the full run."""
    from .cli import code_identity, read_scoring_freeze

    samples, groups, manifest = saved_inputs(run, expected_root)
    identity = code_identity()
    formal = not selections
    if not selections:
        selections = [(key, group) for key in samples for group in groups]
    if len(set(selections)) != len(selections) or any(sample not in samples or group not in groups
                                                     for sample, group in selections):
        raise ValueError("all score selections must uniquely name declared samples and output groups")
    if (output.is_relative_to(expected_root) or output.is_relative_to(manifest.parent)
            or output.is_relative_to(run / "artifacts") or output.is_relative_to(run / "service")):
        raise ValueError("score output must stay outside original saved results and references")
    checklist_path = run / "calibration" / "responsibility-checklist.json.gz"
    with gzip_open(checklist_path, "rt", encoding="utf-8") as stream:
        checklist = json.load(stream)["samples"]
    frozen = None
    if formal:
        if freeze is None:
            raise ValueError("full scoring requires a same-version validation freeze")
        frozen = read_scoring_freeze(freeze, identity)
        if frozen["inputs"] != frozen_inputs(run, expected_root, samples, groups, manifest):
            raise ValueError("saved inputs differ from the validation freeze")
        if frozen["responsibilities_sha256"] != _trace_sha256(checklist_path):
            raise ValueError("responsibility audit differs from the validation freeze")
    tasks = []
    for sample_id, sample in samples.items():
        active = [(group, directory, cases[sample_id]) for group, (directory, cases) in groups.items()
                  if (sample_id, group) in selections]
        if active:
            tasks.append((sample, expected_root, active, output, checklist[sample_id]))
    output.mkdir(parents=True, exist_ok=False)
    records = []
    try:
        context = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(max_workers=ANALYSIS_WORKERS, mp_context=context) as pool:
            for batch in pool.map(_score_sample, tasks):
                records.extend(batch)
                print(json.dumps({"completed": len(records), "declared": len(selections)}), flush=True)
        if formal:
            if frozen["inputs"] != frozen_inputs(run, expected_root, samples, groups, manifest):
                raise ValueError("original inputs changed during scoring")
            if code_identity()["software_id"] != identity["software_id"]:
                raise ValueError("the scorer changed during the frozen run")
            write_json(output / "freeze.json", frozen)
    except BaseException:
        write_json(output / "index.json", {"state": "interrupted", "records_completed": len(records)})
        raise
    totals = {group: combine_layers([record for record in records if record["group"] == group])
              for group in groups if any(record["group"] == group for record in records)}
    if formal and len({tuple(value["layers"][name]["denominator"] for name in LAYERS)
                       for value in totals.values()}) != 1:
        raise ValueError("output groups diverged from the frozen denominator")
    index = output / "index.json"
    draft = output / ".index.json"
    write_json(draft, {"state": "complete" if formal else "calibration", "protocol": PROTOCOL,
                       "parameters": DEFAULT_PARAMETERS.manifest(), "software": identity,
                       "analysis_workers": ANALYSIS_WORKERS, "declared_samples": len(samples),
                       "records": records, "groups": totals})
    try:
        reconcile_scores(draft)
        draft.replace(index)
    except BaseException:
        draft.unlink(missing_ok=True)
        write_json(index, {"state": "interrupted", "records_completed": len(records)})
        raise
    return index
