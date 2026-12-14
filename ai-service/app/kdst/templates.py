"""Nhận xét K-DST giới hạn trong kết quả phân tích của từng video."""

from dataclasses import dataclass

from app.kdst import scorer
from app.kdst.items import ITEM_INDEX, ITEMS, SCORE_LABELS
from app.pose import metrics as pose_metrics
from app.pose.metrics import PoseSeries
from app.schemas.insight import InsightResult

VERSION = "kdst-template-6"

DISCLAIMER = (
    "Nhận xét AI chỉ phản ánh kết quả phân tích video được cung cấp, "
    "không thay thế đánh giá chuyên môn."
)
GENERAL_ADVICE = (
    "Nếu ba mẹ lo lắng về khả năng vận động hoặc nhận thấy bé không còn thực hiện được "
    "kỹ năng từng có, hãy trao đổi với bác sĩ hoặc chuyên gia phù hợp để được hướng dẫn."
)
SAFETY_NOTE = (
    "Ba mẹ nên ở gần để hỗ trợ, lựa chọn không gian và mặt sàn an toàn. "
    "Dừng hoạt động nếu bé mệt, khó chịu hoặc không muốn tiếp tục."
)


@dataclass(frozen=True)
class ItemText:
    steady: str
    unsteady: str
    not_yet: str
    practice: str
    challenge: str


TEXTS: dict[str, ItemText] = {
    "A01": ItemText(
        steady="Mẫu chuyển động bước lên cầu thang được AI phân loại ở mức tương đối ổn định trong video này.",
        unsteady="Mẫu chuyển động bước lên cầu thang được AI phân loại ở mức chưa ổn định trong video này.",
        not_yet="AI chưa ghi nhận bé thực hiện được động tác bước lên cầu thang trong video này.",
        practice="Nếu bé sẵn sàng, làm mẫu bước lên bậc thấp có tay vịn, người lớn ở sát để hỗ trợ.",
        challenge="Tiếp tục hoạt động lên bậc phù hợp với khả năng của bé, có tay vịn và người lớn hỗ trợ khi cần.",
    ),
    "A02": ItemText(
        steady="Mẫu chuyển động bước xuống cầu thang được AI phân loại ở mức tương đối ổn định trong video này.",
        unsteady="Mẫu chuyển động bước xuống cầu thang được AI phân loại ở mức chưa ổn định trong video này.",
        not_yet="AI chưa ghi nhận bé thực hiện được động tác bước xuống cầu thang trong video này.",
        practice="Làm mẫu bước xuống từng bậc thấp có tay vịn, hỗ trợ bé khi cần.",
        challenge="Duy trì hoạt động bước xuống bậc phù hợp với khả năng của bé dưới sự giám sát.",
    ),
    "A03": ItemText(
        steady="Mẫu chuyển động của bài ném bóng qua đầu được AI phân loại ở mức tương đối ổn định trong video này.",
        unsteady="Mẫu chuyển động của bài ném bóng qua đầu được AI phân loại ở mức chưa ổn định trong video này.",
        not_yet="AI chưa ghi nhận bé thực hiện được động tác của bài ném bóng qua đầu trong video này.",
        practice="Dùng bóng mềm, làm mẫu động tác ném trong không gian rộng, không có vật cản.",
        challenge="Tiếp tục chơi ném bóng mềm ở khoảng cách bé thấy thoải mái.",
    ),
    "A04": ItemText(
        steady="Mẫu chuyển động đứng một chân được AI phân loại ở mức tương đối ổn định trong video này.",
        unsteady="Mẫu chuyển động đứng một chân được AI phân loại ở mức chưa ổn định trong video này.",
        not_yet="AI chưa ghi nhận bé thực hiện được động tác đứng một chân trong video này.",
        practice="Chơi giữ thăng bằng trên sàn phẳng, có điểm tựa vững chắc và người lớn ở gần.",
        challenge="Cho bé chơi giữ thăng bằng ở mức bé thấy thoải mái, có điểm tựa khi cần.",
    ),
    "B01": ItemText(
        steady="Mẫu chuyển động giữ tư thế đứng một chân được AI phân loại ở mức tương đối ổn định trong video này.",
        unsteady="Mẫu chuyển động giữ tư thế đứng một chân được AI phân loại ở mức chưa ổn định trong video này.",
        not_yet="AI chưa ghi nhận bé thực hiện được động tác giữ tư thế đứng một chân trong video này.",
        practice="Làm mẫu đứng một chân trên sàn phẳng, cho bé vịn khi cần.",
        challenge="Duy trì trò chơi đứng một chân trên bề mặt ổn định, không ép thời gian.",
    ),
    "B02": ItemText(
        steady="Mẫu chuyển động nhảy lò cò được AI phân loại ở mức tương đối ổn định trong video này.",
        unsteady="Mẫu chuyển động nhảy lò cò được AI phân loại ở mức chưa ổn định trong video này.",
        not_yet="AI chưa ghi nhận bé thực hiện được động tác nhảy lò cò trong video này.",
        practice="Làm mẫu động tác nhảy lò cò tại chỗ trên sàn không trơn, hỗ trợ khi cần.",
        challenge="Tiếp tục chơi nhảy lò cò nếu bé hứng thú, không đặt chỉ tiêu số lần.",
    ),
    "B03": ItemText(
        steady="Mẫu chuyển động bật nhảy về phía trước được AI phân loại ở mức tương đối ổn định trong video này.",
        unsteady="Mẫu chuyển động bật nhảy về phía trước được AI phân loại ở mức chưa ổn định trong video này.",
        not_yet="AI chưa ghi nhận bé thực hiện được động tác bật xa bằng hai chân trong video này.",
        practice="Cùng bé thử bật nhảy nhẹ tại chỗ trên mặt sàn phẳng, không trơn.",
        challenge="Chơi bật nhảy về phía trước trong khoảng trống an toàn, không ép tăng khoảng cách.",
    ),
    "B04": ItemText(
        steady="Mẫu chuyển động của bài bắt bóng được AI phân loại ở mức tương đối ổn định trong video này.",
        unsteady="Mẫu chuyển động của bài bắt bóng được AI phân loại ở mức chưa ổn định trong video này.",
        not_yet="AI chưa ghi nhận bé thực hiện được mẫu chuyển động của bài bắt bóng trong video này.",
        practice="Dùng bóng mềm, chơi lăn hoặc tung nhẹ ở gần theo khả năng của bé.",
        challenge="Tiếp tục chơi bắt bóng mềm ở khoảng cách phù hợp.",
    ),
    "C01": ItemText(
        steady="Mẫu chuyển động của bài chặn bóng bằng chân được AI phân loại ở mức tương đối ổn định trong video này.",
        unsteady="Mẫu chuyển động của bài chặn bóng bằng chân được AI phân loại ở mức chưa ổn định trong video này.",
        not_yet="AI chưa ghi nhận bé thực hiện được mẫu chuyển động của bài chặn bóng bằng chân trong video này.",
        practice="Lăn bóng mềm chậm để bé thử đưa chân chặn, có người lớn ở gần. Không đứng lên bóng.",
        challenge="Duy trì trò chơi chặn bóng mềm chậm trên mặt sàn phẳng.",
    ),
    "C02": ItemText(
        steady="Mẫu chuyển động của bài đập bóng được AI phân loại ở mức tương đối ổn định trong video này.",
        unsteady="Mẫu chuyển động của bài đập bóng được AI phân loại ở mức chưa ổn định trong video này.",
        not_yet="AI chưa ghi nhận bé thực hiện được mẫu chuyển động của bài đập bóng trong video này.",
        practice="Làm mẫu đập bóng tại chỗ với bóng mềm phù hợp, cho bé thử nếu muốn.",
        challenge="Tiếp tục chơi đập bóng tại chỗ theo nhịp bé thấy thoải mái.",
    ),
    "C03": ItemText(
        steady="Mẫu chuyển động của bài bật qua dây được AI phân loại ở mức tương đối ổn định trong video này.",
        unsteady="Mẫu chuyển động của bài bật qua dây được AI phân loại ở mức chưa ổn định trong video này.",
        not_yet="AI chưa ghi nhận bé thực hiện được mẫu chuyển động của bài bật qua dây trong video này.",
        practice="Dùng vạch phẳng trên sàn để chơi bật qua thay cho dây nâng cao.",
        challenge="Tiếp tục bật qua vạch phẳng nếu bé hứng thú.",
    ),
    "C04": ItemText(
        steady="Mẫu chuyển động của bài nhảy dây được AI phân loại ở mức tương đối ổn định trong video này.",
        unsteady="Mẫu chuyển động của bài nhảy dây được AI phân loại ở mức chưa ổn định trong video này.",
        not_yet="AI chưa ghi nhận bé thực hiện được mẫu chuyển động của bài nhảy dây trong video này.",
        practice="Làm mẫu chuyển động tay và bật nhảy riêng biệt trong không gian trống.",
        challenge="Nếu bé sẵn sàng, cho bé thử phối hợp nhảy dây trong không gian đủ rộng, người lớn giám sát.",
    ),
}

_COMMENT = {
    "steady": "Qua phân tích video này, AI nhận diện bé thực hiện hoạt động “{name}” ở mức tương đối ổn định. "
    "Ba mẹ có thể tiếp tục cho bé thực hiện hoạt động phù hợp với khả năng và sự hứng thú của bé.",
    "unsteady": "Qua phân tích video này, AI nhận diện bé thực hiện hoạt động “{name}” ở mức chưa ổn định. "
    "Ba mẹ có thể hỗ trợ bé từng bước và quan sát thêm trong những lần sau.",
    "not_yet": "Qua phân tích video này, AI chưa ghi nhận bé thực hiện được hoạt động “{name}”. "
    "Điều này không có nghĩa là bé chưa có kỹ năng đó. "
    "Ba mẹ có thể làm mẫu, hỗ trợ bé từng bước và quan sát thêm trong những tình huống khác.",
}
_POSITIVE = {
    "steady": ("AI ghi nhận mẫu vận động ở mức tương đối ổn định trong video.",),
    "unsteady": ("AI nhận diện được mẫu chuyển động của hoạt động.",),
}
_WATCH_SIGNS = {
    "unsteady": ("Ba mẹ có thể quan sát thêm cách bé thực hiện và mức độ hỗ trợ "
                 "cần thiết trong những lần chơi khác.",),
    "not_yet": ("Một video chưa đủ để kết luận về khả năng của bé. "
                "Ba mẹ có thể quan sát thêm trong những tình huống khác.",),
}

# Các ngưỡng dưới đây chỉ dùng để mô tả dữ liệu phụ của video bị từ chối.
MIN_TRY_SECONDS = 6
MIN_VISIBLE_RATIO = 0.8
MIN_HIP_SHIFT = 1.5
MOVING_ITEMS = frozenset({"A01", "A02", "B03"})
STAIR_ITEMS = frozenset({"A01", "A02"})
BALL_ITEMS = frozenset({"A03", "B04", "C01", "C02"})
MAX_REASONS = 3

_INSUFFICIENT_CONFIDENCE = "AI chưa đủ căn cứ để đưa ra nhận xét đáng tin cậy."
_REJECTION_REASON = {
    scorer.NO_BODY: "Hệ thống chưa trích xuất đủ dữ liệu khung xương từ video.",
    scorer.OTHER_ITEM: "Mẫu chuyển động AI nhận diện chưa phù hợp với bài đã chọn. "
    "Ba mẹ có thể kiểm tra lại bài và video.",
    scorer.LOW_CONFIDENCE: _INSUFFICIENT_CONFIDENCE,
}


def filming_guide(item: str) -> list[str]:
    """Gợi ý cách quay nếu phụ huynh và bé muốn thử lại."""
    if item in STAIR_ITEMS:
        framing = "Chọn góc thấy toàn thân và hướng di chuyển của bé, đặt máy ngoài lối đi trên cầu thang."
    elif item in BALL_ITEMS:
        framing = "Chọn góc thấy toàn thân bé và khu vực chơi bóng."
    else:
        framing = "Chọn góc thấy toàn thân bé và khu vực bé thực hiện động tác."
    return [
        "Nếu bé sẵn sàng và ba mẹ muốn quay lại, hãy chọn lúc bé thoải mái. "
        "Ưu tiên ở gần để hỗ trợ bé trong khi quay.",
        framing,
        "Nếu thuận tiện, dùng máy cố định, đặt chắc chắn và tránh cản lối đi.",
        SAFETY_NOTE,
    ]


def diagnose(
    assessment: scorer.KdstAssessment,
    seconds: float | None = None,
    visible_ratio: float | None = None,
    hip_shift: float | None = None,
) -> list[str]:
    """Đặt lý do từ scorer trước các chỉ số phụ của video."""
    flipped = assessment.reason == scorer.OTHER_ITEM and {
        assessment.item, assessment.predicted_item
    } == STAIR_ITEMS
    if flipped:
        primary = (
            "AI chưa phân biệt chắc chắn hướng di chuyển trên cầu thang. "
            "Ba mẹ có thể kiểm tra lại bài đã chọn và góc quay."
        )
    else:
        primary = _REJECTION_REASON.get(assessment.reason, _INSUFFICIENT_CONFIDENCE)
    reasons = [primary]

    if seconds is not None and seconds < MIN_TRY_SECONDS:
        reasons.append("Video có thời lượng ngắn, có thể chưa ghi lại đầy đủ quá trình thực hiện.")
    if assessment.reason != scorer.NO_BODY and visible_ratio is not None and visible_ratio < MIN_VISIBLE_RATIO:
        reasons.append("Hệ thống chưa nhận diện rõ khung xương trong một phần video.")
    if assessment.item in MOVING_ITEMS and hip_shift is not None and hip_shift < MIN_HIP_SHIFT:
        reasons.append(
            "Hệ thống ghi nhận độ dịch chuyển trong khung hình thấp. "
            "Ba mẹ có thể kiểm tra vị trí đặt máy nếu muốn quay lại."
        )
    return reasons[:MAX_REASONS]


def watch_signs(level: str) -> list[str]:
    return list(_WATCH_SIGNS.get(level, ()))


def render(assessment: scorer.KdstAssessment, child_age_months: int) -> InsightResult:
    """Chuyển nhãn thành nhận xét. Giữ tham số tuổi để tương thích với service."""
    level = assessment.level
    if not assessment.confident or level not in SCORE_LABELS:
        return uncertain(assessment)

    item = ITEMS[ITEM_INDEX[assessment.item]]
    text = TEXTS[item.code]
    return InsightResult(
        can_assess=True,
        observations=[getattr(text, level)],
        comment=" ".join((_COMMENT[level].format(name=item.name_vi), DISCLAIMER, GENERAL_ADVICE)),
        positives=list(_POSITIVE.get(level, ())),
        next_steps=[
            "Nếu bé hứng thú và sẵn sàng, ba mẹ có thể chọn hoạt động phù hợp với khả năng của bé.",
            text.challenge if level == "steady" else text.practice,
            SAFETY_NOTE,
        ],
        watch_signs=watch_signs(level),
    )


def uncertain(
    assessment: scorer.KdstAssessment,
    seconds: float | None = None,
    pose: PoseSeries | None = None,
) -> InsightResult:
    """Trả lý do và lời khuyên trong trường video_issue mà Mobile hiển thị."""
    name = ITEMS[ITEM_INDEX[assessment.item]].name_vi
    reasons = diagnose(
        assessment,
        seconds=seconds,
        visible_ratio=pose_metrics.detection_ratio(pose) if pose is not None and len(pose.t) else None,
        hip_shift=pose_metrics.hip_shift(pose) if pose is not None else None,
    )
    issue = "\n".join([
        f"AI chưa đủ căn cứ để nhận xét bài “{name}” từ video này.",
        *(f"• {reason}" for reason in reasons),
        "",
        DISCLAIMER,
        GENERAL_ADVICE,
    ])
    return InsightResult(can_assess=False, video_issue=issue, next_steps=filming_guide(assessment.item))


def unavailable(item: str) -> InsightResult:
    """Báo tình trạng hệ thống khi chưa có kết quả từ bộ phân tích K-DST."""
    name = ITEMS[ITEM_INDEX[item]].name_vi
    issue = "\n\n".join((
        f"Hệ thống chưa phân tích được bài “{name}” lúc này.",
        DISCLAIMER,
        GENERAL_ADVICE,
    ))
    return InsightResult(
        can_assess=False,
        video_issue=issue,
        next_steps=["Ba mẹ có thể thử gửi lại video này sau."],
    )
