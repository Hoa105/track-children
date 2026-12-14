"""Chỉ số đánh giá trên mẫu skeleton đã chuẩn hóa."""

import numpy as np

from app.kdst.items import ITEMS, SCORE_LABELS

THRESHOLDS = (0.0, 0.5, 0.6, 0.7, 0.8, 0.9)
ITEM_CODES = tuple(item.code for item in ITEMS)


def confusion(y_true: np.ndarray, y_pred: np.ndarray, k: int = 3) -> np.ndarray:
    counts = np.zeros((k, k), dtype=np.int64)
    np.add.at(counts, (y_true, y_pred), 1)
    return counts


def class_metrics(cm: np.ndarray) -> list[dict]:
    rows = []
    for index, label in enumerate(SCORE_LABELS):
        true_positive = int(cm[index, index])
        support, predicted = int(cm[index].sum()), int(cm[:, index].sum())
        precision = true_positive / predicted if predicted else 0.0
        recall = true_positive / support if support else 0.0
        total = precision + recall
        rows.append(dict(label=label, support=support, predicted=predicted, precision=precision,
                         recall=recall, f1=2 * precision * recall / total if total else 0.0))
    return rows


def macro_f1(cm: np.ndarray) -> float:
    """Mean F1 over classes with true support, as used for checkpoint selection."""
    # Keep the original arithmetic and support convention.
    scores = []
    for index in range(len(cm)):
        support = cm[index].sum()
        if support:
            true_positive = cm[index, index]
            predicted = cm[:, index].sum()
            precision = true_positive / predicted if predicted else 0.0
            recall = true_positive / support
            total = precision + recall
            scores.append(2 * precision * recall / total if total else 0.0)
    return float(np.mean(scores)) if scores else 0.0


def validate_labels(name, values, classes, n=None):
    if values.ndim != 1 or values.dtype.kind not in "iu" or (
        n is not None and len(values) != n
    ) or not len(values) or np.any((values < 0) | (values >= classes)):
        raise ValueError(f"Invalid {name}: expected a nonempty integer vector with labels 0..{classes - 1}")


def validate_probability(name, values, n, classes):
    if (values.shape != (n, classes) or values.dtype.kind != "f"
            or not np.isfinite(values).all() or np.any((values < 0) | (values > 1))
            or not np.allclose(values.sum(axis=1), 1, atol=1e-6, rtol=0)):
        raise ValueError(f"Invalid {name}: expected {n} normalized probability rows of size {classes}")


def majority_predictions(item, train_score, train_item):
    predictions = np.empty_like(item)
    for index in np.unique(item):
        scores = train_score[train_item == index]
        if not len(scores):
            raise ValueError(f"Missing Train examples for evaluation item {ITEM_CODES[index]}")
        predictions[item == index] = np.bincount(scores, minlength=len(SCORE_LABELS)).argmax()
    return predictions


def classification(score, predicted, item):
    matrix = confusion(score, predicted)
    per_item = {}
    item_f1 = []
    for index, code in enumerate(ITEM_CODES):
        mask = item == index
        item_matrix = confusion(score[mask], predicted[mask])
        n, correct = int(item_matrix.sum()), int(item_matrix.trace())
        per_item[code] = dict(n=n, correct=correct, accuracy=correct / n if n else None,
                              confusion=item_matrix.tolist(), per_class=class_metrics(item_matrix))
        if n:
            item_f1.append(macro_f1(item_matrix))
    per_class = class_metrics(matrix)
    n, correct = int(matrix.sum()), int(matrix.trace())
    return dict(
        n=n, correct=correct, sample_accuracy=correct / n,
        mean_per_item_accuracy=float(np.mean([m["accuracy"] for m in per_item.values() if m["n"]])),
        items_present=len(item_f1),
        global_macro_f1_all_3=float(np.mean([row["f1"] for row in per_class])),
        mean_per_item_macro_f1_present_classes=float(np.mean(item_f1)),
        per_class=per_class, per_item=per_item, confusion=matrix.tolist(),
    )


def acceptance(item, item_pred, confidence, threshold):
    # Use the scorer's NumPy scalar comparison, including float32 boundary behavior.
    score_only = np.fromiter((not (value < threshold) for value in confidence),
                             dtype=bool, count=len(confidence))
    matching = item_pred == item
    return score_only, score_only & matching, ~matching, matching & ~score_only


def selective_counts(accepted, correct):
    total, kept = len(accepted), int(accepted.sum())
    good = int((accepted & correct).sum())
    wrong = kept - good
    return dict(n=total, accepted=kept, rejected=total - kept, accepted_correct=good, accepted_wrong=wrong,
                coverage=kept / total if total else None, selective_accuracy=good / kept if kept else None,
                selective_error=wrong / kept if kept else None,
                accepted_wrong_rate_all=wrong / total if total else None)


def selective_metrics(item, score, pred, item_pred, confidence, deploy_threshold):
    thresholds = set(THRESHOLDS)
    if deploy_threshold is not None:
        if not 0 <= deploy_threshold <= 1:
            raise ValueError("Invalid deploy threshold: expected [0, 1]")
        thresholds.add(deploy_threshold)
    correct = pred == score
    table, breakdown = [], None
    for threshold in sorted(thresholds):
        score_only, joint, other_item, low_confidence = acceptance(item, item_pred, confidence, threshold)
        modes = dict(score_only=score_only, joint=joint)
        rejection = lambda mask: dict(other_item=int(other_item[mask].sum()),
                                      low_confidence=int(low_confidence[mask].sum()))
        row = {mode: selective_counts(keep, correct) for mode, keep in modes.items()}
        row["joint"].update(rejection(slice(None)))
        table.append(dict(threshold=threshold, **row))
        if threshold == deploy_threshold:
            breakdown = {}
            for group, values, labels in (("item", item, ITEM_CODES), ("class", score, SCORE_LABELS)):
                breakdown[group] = {}
                for index, label in enumerate(labels):
                    mask = values == index
                    detail = {mode: selective_counts(keep[mask], correct[mask]) for mode, keep in modes.items()}
                    detail["joint"].update(rejection(mask))
                    breakdown[group][label] = detail
    return table, breakdown


def evaluate(item: np.ndarray, score: np.ndarray, score_prob: np.ndarray,
             item_prob: np.ndarray, train_score: np.ndarray, train_item: np.ndarray,
             *, deploy_threshold: float | None = None) -> dict:
    """Evaluate the score head selected by the ground-truth item, before acceptance."""
    validate_labels("item", item, len(ITEMS))
    validate_labels("score", score, len(SCORE_LABELS), len(item))
    validate_labels("train_item", train_item, len(ITEMS))
    validate_labels("train_score", train_score, len(SCORE_LABELS), len(train_item))
    validate_probability("score_prob", score_prob, len(item), len(SCORE_LABELS))
    validate_probability("item_prob", item_prob, len(item), len(ITEMS))
    pred, item_pred = score_prob.argmax(axis=1), item_prob.argmax(axis=1)
    model = classification(score, pred, item)
    baseline_pred = majority_predictions(item, train_score, train_item)
    baseline = classification(score, baseline_pred, item)
    table, breakdown = selective_metrics(item, score, pred, item_pred, score_prob.max(axis=1), deploy_threshold)
    item_matrix = confusion(item, item_pred, len(ITEMS))

    legacy_items = {}
    for code, metrics in model["per_item"].items():
        if metrics["n"]:
            reference = baseline["per_item"][code]
            legacy_items[code] = dict(n=metrics["n"], accuracy=metrics["accuracy"],
                                      macro_f1=macro_f1(np.asarray(metrics["confusion"])),
                                      baseline_accuracy=reference["accuracy"],
                                      baseline_macro_f1=macro_f1(np.asarray(reference["confusion"])),
                                      confusion=metrics["confusion"])
    return dict(
        schema_version=2, n=len(item), model=model, baseline=baseline,
        improvement_pp={key: 100 * (model[key] - baseline[key])
                        for key in ("sample_accuracy", "mean_per_item_accuracy")},
        item_head=dict(accuracy=float((item_pred == item).mean()), confusion=item_matrix.tolist(),
                       support={code: int(item_matrix[index].sum()) for index, code in enumerate(ITEM_CODES)}),
        selective=table, deploy_threshold=deploy_threshold, deploy_breakdown=breakdown,
        # Legacy aliases consumed by train.py and export.py.
        accuracy=model["sample_accuracy"], baseline_accuracy=baseline["mean_per_item_accuracy"],
        macro_f1=model["mean_per_item_macro_f1_present_classes"],
        baseline_macro_f1=baseline["mean_per_item_macro_f1_present_classes"],
        item_recognition_accuracy=float((item_pred == item).mean()), item_confusion=item_matrix.tolist(),
        per_item=legacy_items,
        confidence_coverage=[
            dict(threshold=row["threshold"], coverage=row["score_only"]["coverage"],
                 accuracy=row["score_only"]["selective_accuracy"]) for row in table if row["threshold"] in THRESHOLDS
        ],
    )
