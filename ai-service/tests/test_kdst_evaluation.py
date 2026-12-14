"""Synthetic verification only. These samples are excluded from research results."""

import ast
import csv
import json
from pathlib import Path

import numpy as np
import pytest

from app.kdst import scorer, skeleton
from app.kdst.items import ITEMS
from training.kdst.eval_data import audit_dataset, load_dataset
from training.kdst.evaluate import (
    compare_engines, fingerprints, infer, load_engines, main, metadata, normalized_input,
)
from training.kdst.metrics import acceptance, class_metrics, confusion, evaluate, majority_predictions
from training.kdst.prepare import STORE_LEN

ROOT = Path(__file__).resolve().parents[1]
ONNX = ROOT / "models/kdst/kdst_v1.onnx"
META = ONNX.with_suffix(".json")


def probabilities(predicted, confidence, classes):
    result = np.repeat(((1 - confidence) / (classes - 1))[:, None], classes, axis=1)
    result[np.arange(len(predicted)), predicted] = confidence
    return result


@pytest.fixture
def case():
    return (
        np.array([0, 0, 0, 1]), np.array([0, 1, 2, 2]),
        probabilities(np.array([0, 0, 2, 1]), np.array([0.9, 0.8, 0.6, 0.7]), 3),
        probabilities(np.array([0, 1, 0, 1]), np.full(4, 0.9), 12),
        np.array([0, 0, 1, 2, 2]), np.array([0, 0, 0, 1, 1]),
    )


def test_required_four_sample_fixture(case):
    result = evaluate(*case, deploy_threshold=0.7)
    model, baseline = result["model"], result["baseline"]
    assert model["sample_accuracy"] == baseline["sample_accuracy"] == 0.5
    assert model["mean_per_item_accuracy"] == pytest.approx(1 / 3)
    assert baseline["mean_per_item_accuracy"] == pytest.approx(2 / 3)
    assert result["improvement_pp"]["mean_per_item_accuracy"] == pytest.approx(-100 / 3)
    assert model["confusion"] == [[1, 0, 0], [1, 0, 0], [0, 1, 1]]
    assert baseline["confusion"] == [[1, 0, 0], [1, 0, 0], [1, 0, 1]]
    assert model["global_macro_f1_all_3"] == pytest.approx(4 / 9)
    assert result["macro_f1"] == pytest.approx(5 / 18)
    assert result["accuracy"] == 0.5 and result["baseline_accuracy"] == pytest.approx(2 / 3)
    row = next(row for row in result["selective"] if row["threshold"] == 0.7)
    assert row["score_only"]["accepted"] == 3 and row["score_only"]["accepted_correct"] == 1
    assert row["score_only"]["selective_accuracy"] == pytest.approx(1 / 3)
    assert row["joint"]["accepted"] == 2 and row["joint"]["accepted_correct"] == 1
    assert row["joint"]["selective_accuracy"] == 0.5
    assert row["joint"]["other_item"] == row["joint"]["low_confidence"] == 1
    assert result["deploy_breakdown"]["item"]["A03"]["joint"]["coverage"] is None


def test_baseline_train_only_ties_and_missing_item():
    scores, items = np.array([2, 0, 1, 1]), np.array([0, 0, 1, 1])
    assert majority_predictions(np.array([1, 0, 0, 0]), scores, items).tolist() == [1, 0, 0, 0]
    with pytest.raises(ValueError, match="Missing Train examples .*A03"):
        majority_predictions(np.array([2]), scores, items)


def test_confusion_and_absent_support():
    cm = confusion(np.array([0, 0, 1, 1]), np.array([0, 1, 1, 2]))
    assert cm.tolist() == [[1, 1, 0], [0, 1, 1], [0, 0, 0]]
    first, second, absent = class_metrics(cm)
    assert first["precision"] == 1 and first["recall"] == 0.5
    assert first["f1"] == pytest.approx(2 / 3) and second["f1"] == 0.5
    assert absent["support"] == 0 and absent["predicted"] == 1 and absent["f1"] == 0


@pytest.mark.parametrize("dtype", [np.float32, np.float64])
def test_joint_matches_runtime_at_boundary_wrong_item_and_argmax_tie(dtype):
    threshold = 0.7
    boundary = dtype(threshold)
    below = np.nextafter(boundary, dtype(0))
    above = np.nextafter(boundary, dtype(1))
    score_prob = probabilities(np.zeros(5, dtype=int), np.array([boundary, below, above, below, 0.5], dtype=dtype), 3)
    score_prob[-1] = [0.5, 0.5, 0]
    item_prob = probabilities(np.array([0, 0, 1, 1, 0]), np.full(5, 0.8), 12)
    item_prob[-1] = [0.5, 0.5] + [0] * 10
    selected = np.zeros(5, dtype=int)
    _, joint, wrong_item, low = acceptance(selected, item_prob.argmax(1), score_prob.max(1), threshold)
    runtime = scorer.KdstScorer.__new__(scorer.KdstScorer)
    runtime.version, runtime.min_confidence = "synthetic", threshold
    for index, (scores, items) in enumerate(zip(score_prob, item_prob)):
        runtime.probabilities = lambda *_: (scores, items)
        result = runtime.assess(np.empty(0), ITEMS[0].code)
        assert joint[index] == result.confident
        assert wrong_item[index] == (result.reason == scorer.OTHER_ITEM)
        assert low[index] == (result.reason == scorer.LOW_CONFIDENCE)
        assert result.level == "not_yet"
    assert not joint[1] and not joint[2] and not joint[3]
    assert joint[0] if dtype == np.float64 else joint[0] == (not boundary < threshold)


def test_counts_invariants_and_all_or_no_accepted(case):
    item, score, score_prob, _, train_score, train_item = case
    item_prob = np.eye(12)[item]
    result = evaluate(item, score, score_prob, item_prob, train_score, train_item, deploy_threshold=1)
    previous = {mode: 1 for mode in ("score_only", "joint")}
    for threshold in result["selective"]:
        joint, score_only = threshold["joint"], threshold["score_only"]
        assert joint["accepted"] + joint["low_confidence"] + joint["other_item"] == len(item)
        assert joint["coverage"] <= score_only["coverage"]
        for mode in previous:
            values = threshold[mode]
            assert values["accepted"] + values["rejected"] == len(item)
            assert values["accepted_correct"] + values["accepted_wrong"] == values["accepted"]
            assert values["coverage"] <= previous[mode]
            previous[mode] = values["coverage"]
    assert result["selective"][0]["joint"]["coverage"] == 1
    assert result["selective"][0]["joint"]["selective_accuracy"] == result["accuracy"]
    empty = result["selective"][-1]["joint"]
    assert empty["coverage"] == 0 and empty["selective_accuracy"] is None and empty["selective_error"] is None


@pytest.fixture
def dataset():
    sequences = np.zeros((6, STORE_LEN, skeleton.NUM_JOINTS, 3), dtype=np.float32)
    sequences[:, :, 0, 0] = np.arange(6)[:, None] / 10
    sequences[:, :, :, 2] = 1
    return dict(x=sequences, item=np.zeros(6, dtype=int), score=np.array([0, 1, 2, 2, 0, 1]),
                child=np.array(["A001", "A002", "A003", "A004", "A005", "A006"]),
                view=np.array([1, 2, 3, 1, 2, 3]), trial=np.ones(6, dtype=int),
                split=np.array(["train", "train", "train", "val", "test", "test"]))


@pytest.mark.parametrize(("target", "value", "message"), [
    ("x", np.zeros((6, 3)), "shape"),
    ("score", np.array([0, 1, 2, 2, 0, 3]), "Invalid score"),
    ("split", np.array(["train"] * 6), "three nonempty splits"),
    ("view", np.array([1, 1, 2, 2, 3, 4]), "views"),
    ("normalization_version", np.array(2), "normalization_version"),
])
def test_malformed_dataset_fails(tmp_path, dataset, target, value, message):
    path = tmp_path / "fixture.npz"
    dataset[target] = value
    np.savez(path, **dataset)
    with pytest.raises(ValueError, match=message):
        load_dataset(path)


@pytest.mark.parametrize("value", [np.nan, np.inf])
def test_nonfinite_values_are_rejected(tmp_path, dataset, case, value):
    path = tmp_path / "fixture.npz"
    dataset["x"][0, 0, 0, 0] = value
    np.savez(path, **dataset)
    with pytest.raises(ValueError, match="finite"):
        load_dataset(path)
    case[2][0, 0] = value
    with pytest.raises(ValueError, match="score_prob"):
        evaluate(*case)


def test_leakage_and_duplicate_audits(tmp_path, dataset):
    dataset["child"][3] = dataset["child"][0]
    dataset["x"][3] = dataset["x"][0]
    path = tmp_path / "fixture.npz"
    np.savez(path, **dataset)
    audit = audit_dataset(load_dataset(path))
    assert audit["child_overlap"]["train/val"] == 1
    assert audit["duplicate_keys"] == audit["exact_cross_split_duplicate_sequences"] == 1
    assert len(audit["blockers"]) == 3 and "A001" not in json.dumps(audit)


def test_eval_input_matches_scorer_resampling(dataset):
    converted = normalized_input(dataset["x"])
    expected = np.stack([skeleton.to_model_input(skeleton.resample(x)) for x in dataset["x"]])
    np.testing.assert_array_equal(converted, expected)


def test_legacy_train_and_export_contract(case):
    output = evaluate(*case)
    assert output["macro_f1"] == output["model"]["mean_per_item_macro_f1_present_classes"]
    assert output["confidence_coverage"][-1]["threshold"] == 0.9
    for field in ("accuracy", "macro_f1", "item_recognition_accuracy"):
        assert field in output
    train = ast.parse((ROOT / "training/kdst/train.py").read_text(encoding="utf-8"))
    assert any(ast.unparse(node) == "val['macro_f1'] > best_f1" for node in ast.walk(train)
               if isinstance(node, ast.Compare))


def cli_args(tmp_path, dataset):
    path = tmp_path / "fixture.npz"
    provenance = tmp_path / "provenance.json"
    np.savez(path, **dataset)
    files = dict(data=path, onnx=ONNX, meta=META)
    artifacts = fingerprints(files)
    provenance.write_text(json.dumps(dict(
        sha256={key: value["sha256"] for key, value in artifacts.items()},
        normalization_version=skeleton.NORMALIZATION_VERSION, test_threshold_used="yes",
    )), encoding="utf-8")
    return [token for key, value in dict(**files, provenance=provenance).items()
            for token in (f"--{key}", str(value))]


def test_cli_blocks_leakage_and_preserves_output_directory(tmp_path, dataset):
    dataset["child"][3] = dataset["child"][0]
    args = cli_args(tmp_path, dataset)
    out = tmp_path / "out"
    args += ["--out", str(out)]
    assert main(args) == 2
    assert not (out / "report_v2.json").exists()
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "BLOCKED" and "overlap" in manifest["blocker"]
    with pytest.raises(SystemExit) as error:
        main(args)
    assert error.value.code == 2


def test_cli_provenance_mismatch_blocks_inference(tmp_path, dataset):
    args = cli_args(tmp_path, dataset)
    path = tmp_path / "provenance.json"
    content = json.loads(path.read_text(encoding="utf-8"))
    content["sha256"]["data"] = "0" * 64
    path.write_text(json.dumps(content), encoding="utf-8")
    out = tmp_path / "out"
    assert main([*args, "--out", str(out)]) == 2
    assert "SHA-256 mismatch" in (out / "manifest.json").read_text(encoding="utf-8")


def test_onnx_repeatability_and_cli_outputs(tmp_path, dataset):
    pytest.importorskip("onnxruntime")
    args = cli_args(tmp_path, dataset)
    out = tmp_path / "out"
    assert main([*args, "--out", str(out), "--batch", "2"]) == 0
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["deploy_threshold"] == metadata(META)["min_confidence"]
    assert manifest["artifacts_before"] == manifest["artifacts_after"]
    report = json.loads((out / "report_v2.json").read_text(encoding="utf-8"),
                        parse_constant=lambda value: pytest.fail(value))
    assert report["splits"]["test"]["onnx"]["n"] == 2
    with (out / "coverage.csv").open(encoding="utf-8", newline="") as stream:
        coverage = list(csv.DictReader(stream))
    assert {row["mode"] for row in coverage} == {"score_only", "joint"}
    assert all(int(row["accepted"]) + int(row["rejected"]) == int(row["n"]) for row in coverage)
    assert json.loads((out / "parity.json").read_text(encoding="utf-8"))["status"] == "NOT_RUN"
    engine = load_engines(ONNX, None)["onnx"]
    first = infer(engine, dataset["x"], dataset["item"], 2)
    second = infer(engine, dataset["x"], dataset["item"], 2)
    parity = compare_engines(dataset["item"], first, second, manifest["deploy_threshold"])
    assert parity["score_agreement"] == parity["item_agreement"] == parity["accept_agreement"] == 1
    assert all(error["max_abs"] == 0 for error in parity["differences"].values())
