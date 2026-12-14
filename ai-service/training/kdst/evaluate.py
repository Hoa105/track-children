"""Run frozen K-DST inference on the audited original Val/Test splits."""

import argparse
from datetime import datetime, timezone
from hashlib import file_digest
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path
import platform
import re
import subprocess

import numpy as np

from app.kdst.items import SCORE_LABELS
from app.kdst.skeleton import JOINTS, NORMALIZATION_VERSION, SEQ_LEN, to_model_input
from training.kdst.eval_data import audit_dataset, load_dataset
from training.kdst.eval_report import write_json, write_report, write_results
from training.kdst.metrics import ITEM_CODES, acceptance, evaluate

NEAR_THRESHOLD = 1e-4
DEFINITIONS = {
    "sample_unit": "One trial at one camera angle, normalized OpenPose skeleton",
    "sample_accuracy": "correct / all samples before filtering",
    "mean_per_item_accuracy": "Mean accuracy across items with support",
    "global_macro_f1_all_3": "Mean F1 for all three classes on pooled confusion; zero denominator gives 0",
    "mean_per_item_macro_f1_present_classes": "Mean per-item macro F1 over true-supported classes; legacy checkpoint metric",
    "baseline": "Per-item majority fitted on Train only; ties choose smallest class index",
    "score_only": "Selected score head max probability >= threshold",
    "joint": "Item Head argmax matches selected item and score_only; OTHER_ITEM takes precedence",
    "selective_accuracy": "correct accepted / accepted; null when undefined",
    "threshold_history": "Val thresholds are descriptive; multi-threshold Test results are retrospective",
    "legacy": "accuracy is sample accuracy; baseline_accuracy is mean-per-item; macro_f1 is legacy",
}


def metadata(path):
    meta = json.loads(path.read_text(encoding="utf-8-sig"))
    if (meta.get("normalization_version") != NORMALIZATION_VERSION or meta.get("joints") != list(JOINTS)
            or meta.get("seq_len") != SEQ_LEN or meta.get("score_labels") != list(SCORE_LABELS)
            or [item["code"] for item in meta.get("items", [])] != list(ITEM_CODES)):
        raise ValueError("Model metadata disagrees with deployed skeleton, item or score layout")
    threshold = meta.get("min_confidence")
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not 0 <= threshold <= 1:
        raise ValueError("Model metadata has no valid min_confidence")
    return meta


def fingerprints(paths):
    result = {}
    for label, path in paths.items():
        if path is None:
            continue
        if not path.is_file():
            result[label] = {"status": "missing"}
        else:
            with path.open("rb") as stream:
                result[label] = {"sha256": file_digest(stream, "sha256").hexdigest(),
                                 "bytes": path.stat().st_size}
    return result


def verify_provenance(path, artifacts):
    if path is None:
        raise ValueError("Missing provenance linking the original NPZ with frozen model artifacts")
    provenance = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(provenance, dict) or provenance.get("normalization_version") != NORMALIZATION_VERSION:
        raise ValueError("Provenance must confirm the original normalization_version")
    for name, item in artifacts.items():
        if name in ("data", "onnx", "meta", "checkpoint") and provenance.get("sha256", {}).get(name) != item["sha256"]:
            raise ValueError(f"Provenance SHA-256 mismatch for {name}")
    history = provenance.get("test_threshold_used", "unknown")
    if history not in ("yes", "no", "unknown"):
        raise ValueError("Provenance test_threshold_used must be yes, no or unknown")
    return history


def normalized_input(sequences):
    # Same nearest-frame indices as train.eval_input and skeleton.resample.
    indices = np.linspace(0, sequences.shape[1] - 1, SEQ_LEN).round().astype(int)
    return np.stack([to_model_input(sequence[indices]) for sequence in sequences])


def softmax(logits):
    exp = np.exp(logits - logits.max(axis=-1, keepdims=True))
    return exp / exp.sum(axis=-1, keepdims=True)


def load_engines(onnx, checkpoint):
    engines = {}
    if onnx:
        import onnxruntime as ort

        session = ort.InferenceSession(str(onnx), providers=["CPUExecutionProvider"])
        engines["onnx"] = lambda x: (session.run(["score_logits", "item_logits"], {"skeleton": x}), softmax)
    if checkpoint:
        import torch

        from training.kdst.model import KdstNet

        model = KdstNet(num_items=len(ITEM_CODES))
        model.load_state_dict(torch.load(checkpoint, map_location="cpu", weights_only=True))
        model.eval()

        def pytorch(x):
            with torch.no_grad():
                logits = model(torch.from_numpy(x))
                return tuple(value.numpy() for value in logits), lambda y: torch.from_numpy(y).softmax(-1).numpy()

        engines["pytorch"] = pytorch
    return engines


def infer(engine, sequences, item, batch_size):
    predictions = {key: [] for key in ("score_logits", "item_logits", "score_prob", "item_prob")}
    for start in range(0, len(item), batch_size):
        batch = slice(start, start + batch_size)
        selected = item[batch]
        (scores, items), to_probability = engine(normalized_input(sequences[batch]))
        if (scores.shape != (len(selected), len(ITEM_CODES), len(SCORE_LABELS))
                or items.shape != (len(selected), len(ITEM_CODES))
                or not np.isfinite(scores).all() or not np.isfinite(items).all()):
            raise ValueError("Unexpected inference outputs")
        chosen = scores[np.arange(len(selected)), selected]
        for key, values in (("score_logits", scores), ("item_logits", items),
                            ("score_prob", to_probability(chosen)), ("item_prob", to_probability(items))):
            predictions[key].append(values)
    return {key: np.concatenate(values) for key, values in predictions.items()}


def compare_engines(item, left, right, threshold):
    result = {"n": len(item), "near_threshold_tolerance": NEAR_THRESHOLD, "differences": {}}
    for key in left:
        delta = np.abs(left[key].astype(np.float64) - right[key])
        result["differences"][key] = dict(max_abs=float(delta.max()), mean_abs=float(delta.mean()))
    left_conf, right_conf = (values["score_prob"].max(1) for values in (left, right))
    left_item, right_item = (values["item_prob"].argmax(1) for values in (left, right))
    same_score = left["score_prob"].argmax(1) == right["score_prob"].argmax(1)
    same_accept = acceptance(item, left_item, left_conf, threshold)[1] == acceptance(
        item, right_item, right_conf, threshold,
    )[1]
    near = (np.abs(left_conf.astype(float) - threshold) <= NEAR_THRESHOLD) | (
        np.abs(right_conf.astype(float) - threshold) <= NEAR_THRESHOLD
    )
    return dict(**result, score_agreement=float(same_score.mean()),
                item_agreement=float((left_item == right_item).mean()),
                accept_agreement=float(same_accept.mean()), accept_disagreements=int((~same_accept).sum()),
                near_threshold_n=int(near.sum()), near_threshold_accept_disagreements=int((near & ~same_accept).sum()))


def git_value(*args):
    root = Path(__file__).resolve().parents[3]
    try:
        result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False)
    except FileNotFoundError:
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def package_versions():
    versions = {"python": platform.python_version(), "numpy": np.__version__}
    for name in ("torch", "onnxruntime"):
        try:
            versions[name] = version(name)
        except PackageNotFoundError:
            versions[name] = None
    return versions


def report_split(data, split, engines, batch, threshold):
    mask, train = data["split"] == split, data["split"] == "train"
    item, score = data["item"][mask], data["score"][mask]
    predictions, metrics = {}, {}
    for name, engine in engines.items():
        output = infer(engine, data["x"][mask], item, batch)
        predictions[name] = output
        row = evaluate(item, score, output["score_prob"], output["item_prob"],
                       data["score"][train], data["item"][train], deploy_threshold=threshold)
        correct = output["score_prob"].argmax(1) == score
        row["per_view"] = {}
        views = data["view"][mask]
        for view in (1, 2, 3):
            visible = views == view
            n, hits = int(visible.sum()), int(correct[visible].sum())
            row["per_view"][str(view)] = dict(n=n, correct=hits, accuracy=hits / n if n else None)
        metrics[name] = row
    parity = compare_engines(item, predictions["pytorch"], predictions["onnx"], threshold) if len(engines) == 2 else None
    return metrics, parity


def run(args):
    args.out.mkdir(parents=True, exist_ok=False)
    paths = {name: getattr(args, name) for name in ("data", "onnx", "meta", "checkpoint", "provenance", "legacy_report")}
    before = fingerprints(paths)
    detected_commit = git_value("rev-parse", "HEAD")
    source = Path(__file__).resolve().parent
    source_files = {name: source / name for name in ("evaluate.py", "metrics.py", "eval_data.py", "eval_report.py")}
    manifest = dict(
        status="BLOCKED", commit=detected_commit or args.source_commit,
        branch=git_value("branch", "--show-current"),
        git_dirty=bool(git_value("status", "--porcelain")) if detected_commit else None,
        source_files=fingerprints(source_files), data_audit="not_run",
        started_at_utc=datetime.now(timezone.utc).isoformat(), platform=platform.platform(), device="CPU",
        versions=package_versions(), artifacts_before=before, definitions=DEFINITIONS,
        primary_engine="onnx" if args.onnx else "pytorch", batch_size=args.batch,
        command=["python", "-m", "training.kdst.evaluate",
                 *(token for name, path in paths.items() if path for token in (f"--{name.replace('_', '-')}", f"<{name}>")),
                 "--out", "<output>", "--batch", str(args.batch)],
        splits=["val", "test"], deploy_threshold=None, test_threshold_used="unknown",
    )
    parity = {"status": "NOT_RUN", "reason": "No verified paired inference run"}
    report = None
    try:
        if args.source_commit and detected_commit and args.source_commit != detected_commit:
            raise ValueError("Invalid source commit: provided commit differs from Git HEAD")
        if before["meta"].get("status") != "missing":
            meta = metadata(args.meta)
            manifest.update(model_version=meta["version"], deploy_threshold=float(meta["min_confidence"]))
        missing = [name for name, value in before.items() if value.get("status") == "missing"]
        if missing:
            raise ValueError("Missing artifacts: " + ", ".join(missing))
        data = load_dataset(args.data)
        dataset = audit_dataset(data)
        write_json(args.out / "dataset_summary.json", dataset)
        manifest["data_audit"] = "failed" if dataset["blockers"] else "passed"
        if dataset["blockers"]:
            raise ValueError("; ".join(dataset["blockers"]))
        manifest["test_threshold_used"] = verify_provenance(args.provenance, before)
        engines = load_engines(args.onnx, args.checkpoint)
        results, comparisons = {}, {}
        for split in ("val", "test"):
            results[split], comparisons[split] = report_split(
                data, split, engines, args.batch, manifest["deploy_threshold"],
            )
        if len(engines) == 2:
            parity = dict(status="MEASURED", splits=comparisons)
        else:
            parity["reason"] = "Only one inference engine supplied"
        report = dict(schema_version=2, definitions=DEFINITIONS, splits=results,
                      primary_engine=manifest["primary_engine"])
        manifest["status"] = "PASS_EXPERIMENT"
    except Exception as error:
        # Expected audit errors describe only aggregate data. Do not publish engine paths or payloads.
        known = str(error)
        allowed = ("Missing", "Invalid", "Expected", "Child identifiers", "Duplicate", "Exact duplicate",
                   "Provenance", "Model metadata", "NPZ normalization", "Unexpected inference")
        manifest["blocker"] = known if isinstance(error, ValueError) and known.startswith(allowed) else (
            f"{type(error).__name__} while reading data or running frozen inference"
        )
    manifest["artifacts_after"] = fingerprints(paths)
    if before != manifest["artifacts_after"]:
        manifest.update(status="BLOCKED", blocker="Input artifact changed during evaluation")
        report, parity = None, {"status": "NOT_RUN", "reason": "Input artifact changed during evaluation"}
    write_json(args.out / "manifest.json", manifest)
    write_json(args.out / "parity.json", parity)
    if report is not None:
        write_report(args.out, report)
    write_results(args.out, manifest, report, parity)
    (args.out / "run.log").write_text(
        " ".join(manifest["command"]) + "\n" + manifest["status"] + "\n" + manifest.get("blocker", "") + "\n",
        encoding="utf-8",
    )
    print(manifest["status"], manifest.get("blocker", ""))
    return 0 if manifest["status"] == "PASS_EXPERIMENT" else 2


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("data", "meta", "out"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    for name in ("onnx", "checkpoint", "provenance", "legacy-report"):
        parser.add_argument(f"--{name}", type=Path)
    parser.add_argument("--source-commit", help="Full commit SHA for a source snapshot without Git")
    parser.add_argument("--batch", type=int, default=128)
    args = parser.parse_args(argv)
    if args.batch < 1 or not (args.checkpoint or args.onnx):
        parser.error("A positive batch size and at least one of --onnx or --checkpoint are required")
    if args.source_commit and not re.fullmatch(r"[0-9a-f]{40}", args.source_commit):
        parser.error("--source-commit must be a full Git SHA-1")
    try:
        return run(args)
    except FileExistsError:
        parser.error("--out must be a new directory")


if __name__ == "__main__":
    raise SystemExit(main())
