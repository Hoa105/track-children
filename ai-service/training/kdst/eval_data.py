"""Validation and aggregate audit for the original K-DST NPZ."""

from collections import Counter
from hashlib import sha256
from itertools import combinations
import re

import numpy as np

from app.kdst.items import SCORE_LABELS
from app.kdst.skeleton import NORMALIZATION_VERSION, NUM_JOINTS
from training.kdst.metrics import ITEM_CODES, validate_labels
from training.kdst.prepare import STORE_LEN

SPLITS = ("train", "val", "test")
FIELDS = ("x", "item", "score", "split", "child", "trial", "view")


def load_dataset(path):
    with np.load(path, allow_pickle=False) as source:
        missing = set(FIELDS) - set(source.files)
        if missing:
            raise ValueError(f"Missing NPZ fields: {', '.join(sorted(missing))}")
        data = {name: source[name] for name in FIELDS}
        data["normalization_version"] = None
        if "normalization_version" in source:
            version = source["normalization_version"]
            if version.shape != () or version.dtype.kind not in "iu" or int(version) != NORMALIZATION_VERSION:
                raise ValueError("NPZ normalization_version is incompatible")
            data["normalization_version"] = int(version)
    n = len(data["item"]) if data["item"].ndim else 0
    sequence = data["x"]
    if (sequence.shape != (n, STORE_LEN, NUM_JOINTS, 3) or sequence.dtype != np.float32
            or not np.isfinite(sequence).all()):
        raise ValueError(f"Expected finite float32 x with shape (N, {STORE_LEN}, {NUM_JOINTS}, 3)")
    validate_labels("item", data["item"], len(ITEM_CODES), n)
    validate_labels("score", data["score"], len(SCORE_LABELS), n)
    for name in ("split", "child"):
        if data[name].shape != (n,) or data[name].dtype.kind != "U":
            raise ValueError(f"Expected a Unicode vector for {name}")
    if set(data["split"]) != set(SPLITS):
        raise ValueError("Expected only the three nonempty splits train, val and test")
    for name in ("trial", "view"):
        values = data[name]
        if values.shape != (n,) or values.dtype.kind not in "iu" or np.any(values < 1):
            raise ValueError(f"Expected positive integer {name} values")
    if np.any(data["view"] > 3):
        raise ValueError("Expected views 1..3")
    if any(not re.fullmatch(r"[ABC][0-9]+", child) or child[0] != ITEM_CODES[item][0]
           for child, item in zip(data["child"], data["item"])):
        raise ValueError("Invalid child identifier format or item group mismatch")
    return data


def audit_dataset(data):
    summary = dict(
        splits={}, child_overlap={}, duplicate_keys=0, exact_duplicate_sequences=0,
        exact_cross_split_duplicate_sequences=0, blockers=[],
        normalization_version_npz=data["normalization_version"],
    )
    child_sets = {}
    for split in SPLITS:
        mask = data["split"] == split
        children, items, labels, views = (data[name][mask] for name in ("child", "item", "score", "view"))
        child_sets[split] = set(children)
        counts = {}
        for dimension, values, names in (
            ("item", items, ITEM_CODES), ("class", labels, SCORE_LABELS),
            ("view", views - 1, ("1", "2", "3")), ("group", items // 4, ("A", "B", "C")),
        ):
            counts[dimension] = {
                name: dict(samples=int((values == index).sum()),
                           child_codes=len(set(children[values == index])))
                for index, name in enumerate(names)
            }
        summary["splits"][split] = dict(samples=int(mask.sum()), child_codes=len(child_sets[split]), **counts)
    for left, right in combinations(SPLITS, 2):
        summary["child_overlap"][f"{left}/{right}"] = len(child_sets[left] & child_sets[right])
    keys = Counter(zip(*(data[name] for name in ("child", "item", "trial", "view"))))
    summary["duplicate_keys"] = sum(count - 1 for count in keys.values())
    seen = {}
    for sequence, split in zip(data["x"], data["split"]):
        digest = sha256(sequence.tobytes()).digest()
        previous = seen.setdefault(digest, split)
        if previous != split:
            summary["exact_cross_split_duplicate_sequences"] += 1
    summary["exact_duplicate_sequences"] = len(data["x"]) - len(seen)
    train = data["split"] == "train"
    missing_items = set(data["item"][~train]) - set(data["item"][train])
    missing_labels = set(range(len(SCORE_LABELS))) - set(data["score"][train])
    blockers = summary["blockers"]
    if any(summary["child_overlap"].values()):
        blockers.append("Child identifiers overlap across splits")
    if summary["duplicate_keys"]:
        blockers.append("Duplicate (child,item,trial,view) keys")
    if summary["exact_cross_split_duplicate_sequences"]:
        blockers.append("Exact duplicate skeleton sequences across splits")
    if missing_items:
        blockers.append("Missing Train examples for " + ", ".join(ITEM_CODES[index] for index in sorted(missing_items)))
    if missing_labels:
        blockers.append("Missing Train labels: " + ", ".join(SCORE_LABELS[index] for index in sorted(missing_labels)))
    return summary
