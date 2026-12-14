"""Write aggregate evaluation results without sample-level data."""

import csv
import json

from app.kdst.items import SCORE_LABELS
from training.kdst.metrics import ITEM_CODES


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def write_csv(path, rows):
    if rows:
        fields = list(dict.fromkeys(key for row in rows for key in row))
        with path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)


def confusion_rows(matrix, labels):
    return [dict(actual_label=label, **dict(zip(labels, counts))) for label, counts in zip(labels, matrix)]


def write_report(out, report):
    write_json(out / "report_v2.json", report)
    accuracy, coverage, items, classes, selective = [], [], [], [], []
    for split, engines in report["splits"].items():
        for engine, results in engines.items():
            prefix = dict(split=split, engine=engine)
            for source in ("model", "baseline"):
                values = results[source]
                scope = dict(**prefix, source=source)
                accuracy.append(dict(**scope, **{key: value for key, value in values.items()
                                                 if not isinstance(value, (list, dict))}))
                classes.extend(dict(**scope, item="all", **row) for row in values["per_class"])
                write_csv(out / f"confusion_{split}_{engine}_{source}.csv",
                          confusion_rows(values["confusion"], SCORE_LABELS))
                for code, item in values["per_item"].items():
                    items.append(dict(**scope, item=code, n=item["n"], correct=item["correct"], accuracy=item["accuracy"]))
                    classes.extend(dict(**scope, item=code, **row) for row in item["per_class"])
                    write_csv(out / f"confusion_{split}_{engine}_{source}_{code}.csv",
                              confusion_rows(item["confusion"], SCORE_LABELS))
            write_csv(out / f"confusion_{split}_{engine}_item_head.csv",
                      confusion_rows(results["item_head"]["confusion"], ITEM_CODES))
            for threshold in results["selective"]:
                for mode in ("score_only", "joint"):
                    coverage.append(dict(**prefix, threshold=threshold["threshold"], mode=mode, **threshold[mode]))
            for dimension, groups in results["deploy_breakdown"].items():
                for group, modes in groups.items():
                    for mode, values in modes.items():
                        selective.append(dict(**prefix, dimension=dimension, group=group,
                                              threshold=results["deploy_threshold"], mode=mode, **values))
    for name, rows in (("accuracy_comparison", accuracy), ("coverage", coverage), ("per_item", items),
                       ("per_class", classes), ("selective_breakdown", selective)):
        write_csv(out / f"{name}.csv", rows)


def format_value(value):
    return "N/A" if value is None else f"{value:.4f}"


def write_results(out, manifest, report, parity):
    lines = [
        "# Đánh giá ST-GCN đóng băng", "",
        f"Trạng thái thực nghiệm **{manifest['status']}**.", "",
        f"Ngưỡng triển khai trong metadata là **{format_value(manifest['deploy_threshold'])}**.", "",
    ]
    if report is None:
        lines.extend([manifest.get("blocker", "Chưa có kết quả Val/Test."), ""])
    else:
        lines.extend([
            "| Split | Engine | N | Model micro | Baseline micro | Model mean-item | Baseline mean-item | "
            "Model Macro-F1 gộp | Baseline Macro-F1 gộp | Model F1 legacy | Baseline F1 legacy |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ])
        for split, engines in report["splits"].items():
            for engine, scores in engines.items():
                columns = [split, engine, str(scores["n"])]
                for key in ("sample_accuracy", "mean_per_item_accuracy", "global_macro_f1_all_3",
                            "mean_per_item_macro_f1_present_classes"):
                    columns.extend(format_value(scores[source][key]) for source in ("model", "baseline"))
                lines.append("| " + " | ".join(columns) + " |")
        lines.extend(["", "| Split | Engine | Mode | Accepted / N | Coverage | Selective Accuracy |",
                      "| --- | --- | --- | ---: | ---: | ---: |"])
        for split, engines in report["splits"].items():
            for engine, scores in engines.items():
                row = next(row for row in scores["selective"] if row["threshold"] == manifest["deploy_threshold"])
                for mode in ("score_only", "joint"):
                    values = row[mode]
                    lines.append(f"| {split} | {engine} | {mode} | {values['accepted']} / {values['n']} "
                                 f"| {format_value(values['coverage'])} | {format_value(values['selective_accuracy'])} |")
        lines.extend(["", "Xem dataset_summary.json, report_v2.json và các tệp CSV để đối chiếu thống kê split, "
                      "ngưỡng, lớp, bài, góc quay và Item Head.", ""])
    lines.extend([
        f"Đối chiếu PyTorch và ONNX có trạng thái **{parity['status']}** trong parity.json.", "",
        "Mỗi mẫu là một lần thử tại một góc quay. Split được kiểm tra theo mã định danh trẻ. "
        "Mã khác nhau chưa xác nhận là các cá nhân khác nhau. Score Head dùng bài đã chọn và baseline chỉ dùng Train.", "",
        "Coverage joint đo điều kiện chấp nhận sau tiền xử lý trên skeleton OpenPose. "
        "Cần thực nghiệm video MediaPipe riêng để đo bước nhận diện cơ thể, kiểm tra chất lượng và độ bao phủ toàn pipeline.", "",
        "Bảng ngưỡng Val dùng để mô tả. Bảng Test nhiều ngưỡng là hồi cứu. "
        f"Thông tin sử dụng Test khi chọn ngưỡng từ provenance là **{manifest['test_threshold_used']}**. "
        "Báo cáo legacy đã đề xuất 0.7 trong phần kết quả Test, nên cần làm rõ lịch sử lựa chọn trước khi tuyên bố xác nhận độc lập.", "",
        "Các báo cáo cũ dùng Accuracy theo mẫu cho model, trung bình theo bài cho baseline và Macro-F1 legacy. "
        "Chỉ đối chiếu giá trị khi đã xác nhận cùng tập mẫu, mô hình và định nghĩa chỉ số.", "",
    ])
    (out / "results.md").write_text("\n".join(lines), encoding="utf-8")
