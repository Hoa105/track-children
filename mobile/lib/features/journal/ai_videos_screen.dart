import 'package:flutter/material.dart';

import '../../app_colors.dart';
import '../../app_layout.dart';
import '../../models/video_insight.dart';
import '../../services/demo_store.dart';
import 'journal_screen.dart';
import 'journal_theme.dart';
import '../../models/progress_review.dart';
import 'progress_review_view.dart';
import 'review_history_screen.dart';

const _heading = TextStyle(
  fontSize: 20,
  fontWeight: FontWeight.w700,
  color: JournalColors.textPrimary,
);
const _title = TextStyle(
  fontSize: 16,
  fontWeight: FontWeight.w600,
  color: JournalColors.textPrimary,
);
const _body = TextStyle(
  fontSize: 14,
  height: 1.5,
  color: JournalColors.textPrimary,
);
const _errorText = Color(0xFF7A4B00);
const _caption = TextStyle(
  fontSize: 12,
  height: 1.5,
  color: JournalColors.textSecondary,
);
String _dateLabel(DateTime date) =>
    '${date.day.toString().padLeft(2, '0')}/${date.month.toString().padLeft(2, '0')}/${date.year}';

/// Video nhật ký AI nhận xét được (đã xong, đủ rõ) — dùng cho đánh giá tổng hợp.
bool usableInsight(VideoInsight insight) =>
    insight.status == 'done' && (insight.result?.canAssess ?? false);

/// Analysed diary videos + one AI review over all of them.
///
/// The time range picker sits on top: "Đánh giá tổng hợp" summarises every
/// analysed video (all activities) filmed in that range into one review.
/// Below: the latest review, a link to the review history screen, and the
/// videos in the range.
class AiVideosScreen extends StatefulWidget {
  const AiVideosScreen({super.key, required this.childId});
  final String childId;
  @override
  State<AiVideosScreen> createState() => _AiVideosScreenState();
}

/// Số video tối đa trong một lần đánh giá (backend NewProgressReview).
const maxReviewVideos = 60;

class _AiVideosScreenState extends State<AiVideosScreen> {
  /// Null = từ video đầu tiên đến video mới nhất (tự mở rộng khi có video mới).
  DateTimeRange? _picked;
  List<ProgressReview> _history = [];
  String? _historyError;
  String? _reviewError;
  bool _loadingHistory = true;
  bool _reviewing = false;

  static DateTime _day(DateTime d) => DateTime(d.year, d.month, d.day);
  static DateTime _entryDay(Map<String, dynamic> entry) =>
      _day(DateTime.parse(entry['date'] as String));

  @override
  void initState() {
    super.initState();
    _refreshPending();
    _loadHistory();
  }

  /// Nhận xét còn đang chạy: hỏi lại server một lần khi mở màn hình.
  Future<void> _refreshPending() async {
    final store = DemoStore.instance;
    for (final entry in store.analysedJournalEntries(widget.childId)) {
      final insight = VideoInsight.fromJson(
        Map<String, dynamic>.from(entry['insight'] as Map),
      );
      if (insight.finished) continue;
      try {
        await store.refreshJournalInsight(
          widget.childId,
          entry['id'] as String,
        );
      } on Exception {
        return; // mất mạng: giữ trạng thái đã lưu
      }
    }
  }

  Future<void> _loadHistory() async {
    setState(() {
      _loadingHistory = true;
      _historyError = null;
    });
    try {
      final history = await DemoStore.instance.progressReviews(widget.childId);
      if (!mounted) return;
      setState(() => _history = history);
    } on ApiException catch (e) {
      if (mounted) setState(() => _historyError = e.message);
    } finally {
      if (mounted) setState(() => _loadingHistory = false);
    }
  }

  Future<void> _refreshAll() => Future.wait([_refreshPending(), _loadHistory()]);

  DateTimeRange _fullRange(List<Map<String, dynamic>> entries) {
    final days = entries.map(_entryDay).toList()..sort();
    final today = _day(DateTime.now());
    return days.isEmpty
        ? DateTimeRange(start: today, end: today)
        : DateTimeRange(start: days.first, end: days.last);
  }

  Future<void> _pickRange(DateTimeRange full, DateTimeRange current) async {
    final today = _day(DateTime.now());
    final picked = await showDateRangePicker(
      context: context,
      firstDate: full.start,
      lastDate: full.end.isAfter(today) ? full.end : today,
      initialDateRange: current,
      helpText: 'Chọn khoảng thời gian quay video',
      saveText: 'Áp dụng',
    );
    if (picked != null && mounted) {
      setState(
        () => _picked = DateTimeRange(
          start: _day(picked.start),
          end: _day(picked.end),
        ),
      );
    }
  }

  Future<void> _review(List<String> insightIds) async {
    setState(() {
      _reviewing = true;
      _reviewError = null;
    });
    try {
      final review = await _requestReview(insightIds);
      if (!mounted) return;
      if (review == null) return;
      // Cùng tập video: server trả lại lần đánh giá cũ → không thêm trùng
      setState(
        () => _history = [review, ..._history.where((r) => r.id != review.id)],
      );
    } on ApiException catch (e) {
      if (mounted) setState(() => _reviewError = e.message);
    } finally {
      if (mounted) setState(() => _reviewing = false);
    }
  }

  Future<ProgressReview?> _requestReview(List<String> insightIds) async {
    final store = DemoStore.instance;
    try {
      return await store.createProgressReview(widget.childId, insightIds);
    } on ApiException catch (error) {
      if (error.statusCode != 428) rethrow;
      if (!mounted) return null;
      if (!store.canEditChild(widget.childId, 'activities')) {
        throw ApiException(
          403,
          'Cần quyền sửa hoạt động để tạo đánh giá bằng AI bên ngoài.',
        );
      }
      final confirmed = await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('Đồng ý gửi dữ liệu để tổng hợp?'),
          content: const Text(
            'Nhận xét và số đo đã lưu của các hoạt động ngoài K-DST có thể '
            'được gửi tới dịch vụ AI bên ngoài để tổng hợp.',
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context, false),
              child: const Text('Hủy'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(context, true),
              child: const Text('Đồng ý và tổng hợp'),
            ),
          ],
        ),
      );
      if (!mounted || confirmed != true) return null;
      return store.createProgressReview(
        widget.childId,
        insightIds,
        cloudConsent: true,
      );
    }
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: DemoStore.instance,
    builder: (context, _) {
      final all = DemoStore.instance.analysedJournalEntries(widget.childId);
      final full = _fullRange(all);
      final range = _picked ?? full;
      final inRange = [
        for (final e in all)
          if (!_entryDay(e).isBefore(range.start) &&
              !_entryDay(e).isAfter(range.end))
            e,
      ];
      final groups = _ActivityVideos.group(inRange);
      // Ngày nhật ký (ngày quay thực tế) của từng video, mới nhất trước
      final dates = <String, DateTime>{
        for (final e in all)
          (e['insight'] as Map)['id'] as String: _entryDay(e),
      };
      final usable = [
        for (final g in groups)
          for (final (entry, insight) in g.entries)
            if (usableInsight(insight)) (insight.id, _entryDay(entry)),
      ]..sort((a, b) => b.$2.compareTo(a.$2));
      final reviewIds = [
        for (final (id, _) in usable.take(maxReviewVideos)) id,
      ];
      final activities = {
        for (final g in groups)
          if (g.usableIds.isNotEmpty) g.name,
      }.length;
      (DateTime, DateTime) period(ProgressReview r) {
        final days = [for (final id in r.insightIds) ?dates[id]]..sort();
        return days.isEmpty
            ? (r.periodFrom, r.periodTo)
            : (days.first, days.last);
      }

      final latest = _history.firstOrNull;
      return JournalTheme(
        builder: (context) => Scaffold(
          backgroundColor: JournalColors.background,
          appBar: AppBar(
            backgroundColor: JournalColors.background,
            foregroundColor: JournalColors.textPrimary,
            surfaceTintColor: Colors.transparent,
            scrolledUnderElevation: 0,
            iconTheme: const IconThemeData(color: JournalColors.textPrimary),
            title: const Text('Video đã phân tích AI', style: _heading),
          ),
          body: RefreshIndicator(
            color: JournalColors.primary,
            onRefresh: _refreshAll,
            child: ListView(
              physics: const AlwaysScrollableScrollPhysics(),
              padding: const EdgeInsets.fromLTRB(
                AppLayout.pagePadding,
                8,
                AppLayout.pagePadding,
                32,
              ),
              children: [
              if (all.isEmpty)
                const _Panel(
                  child: Column(
                    children: [
                      Icon(
                        Icons.smart_display_outlined,
                        size: 48,
                        color: JournalColors.primary,
                      ),
                      SizedBox(height: 16),
                      Text(
                        'Chưa có video nào được AI nhận xét',
                        style: _title,
                        textAlign: TextAlign.center,
                    ),
                    SizedBox(height: 8),
                    Text(
                      'Quay video khi cùng bé làm một hoạt động rồi chọn '
                      '"Nhờ AI nhận xét" để theo dõi bé qua thời gian.',
                      style: _body,
                      textAlign: TextAlign.center,
                    ),
                  ],
                ),
              )
            else ...[
              _Panel(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    const Text('Đánh giá tổng hợp', style: _title),
                    const SizedBox(height: 4),
                    const Text(
                      'Tổng hợp các video có kết quả đủ căn cứ trong '
                      'khoảng thời gian này.',
                      style: _caption,
                    ),
                    const SizedBox(height: 12),
                    Row(
                      children: [
                        Expanded(
                          child: OutlinedButton.icon(
                            onPressed: _reviewing
                                ? null
                                : () => _pickRange(full, range),
                            icon: const Icon(Icons.date_range_outlined),
                            label: Text(
                              '${_dateLabel(range.start)} – '
                              '${_dateLabel(range.end)}',
                            ),
                          ),
                        ),
                        if (_picked != null)
                          TextButton(
                            onPressed: _reviewing
                                ? null
                                : () => setState(() => _picked = null),
                            child: const Text('Tất cả'),
                          ),
                      ],
                    ),
                    const SizedBox(height: 10),
                    Wrap(
                      spacing: 8,
                      runSpacing: 6,
                      children: [
                        _StatPill(
                          label: '${usable.length} video AI đã nhận xét',
                          highlight: usable.length >= 2,
                        ),
                        _StatPill(label: '$activities hoạt động'),
                        if (inRange.length > usable.length)
                          _StatPill(
                            label:
                                '${inRange.length - usable.length} chưa đạt',
                          ),
                      ],
                    ),
                    if (usable.length < 2) ...[
                      const SizedBox(height: 6),
                      const Text(
                        'Bạn cần ít nhất 2 video AI đã nhận xét để tổng hợp.',
                        style: _caption,
                      ),
                    ],
                    if (usable.length > maxReviewVideos) ...[
                      const SizedBox(height: 6),
                      const Text(
                        'Khoảng này có nhiều video, AI sẽ tổng hợp '
                        '$maxReviewVideos video gần nhất.',
                        style: _caption,
                      ),
                    ],
                    const SizedBox(height: 12),
                    FilledButton.icon(
                      // Tạo đánh giá tổng hợp cần quyền sửa "Nhật ký" (người chỉ xem chỉ đọc lại)
                      onPressed:
                          usable.length >= 2 &&
                              !_reviewing &&
                              DemoStore.instance.canEditChild(
                                widget.childId,
                                'diary',
                              )
                          ? () => _review(reviewIds)
                          : null,
                      style: FilledButton.styleFrom(
                        backgroundColor: JournalColors.primary,
                        minimumSize: const Size.fromHeight(48),
                      ),
                      icon: _reviewing
                          ? const SizedBox(
                              width: 18,
                              height: 18,
                              child: CircularProgressIndicator(
                                strokeWidth: 2,
                                color: Colors.white,
                              ),
                            )
                          : const Icon(Icons.insights_rounded),
                      label: Text(
                        _reviewing
                            ? 'AI đang tổng hợp các video…'
                            : 'Đánh giá tổng hợp',
                      ),
                    ),
                    if (_reviewError != null) ...[
                      const SizedBox(height: 12),
                      Text(
                        _reviewError!,
                        style: _body.copyWith(color: _errorText),
                      ),
                    ],
                  ],
                ),
              ),
              const SizedBox(height: 24),
              Row(
                children: [
                  const Expanded(
                    child: Text('Kết quả gần nhất', style: _title),
                  ),
                  if (_history.isNotEmpty)
                    TextButton.icon(
                      onPressed: () => Navigator.of(context).push<void>(
                        MaterialPageRoute(
                          builder: (_) => ReviewHistoryScreen(
                            reviews: _history,
                            period: period,
                          ),
                        ),
                      ),
                      icon: const Icon(Icons.history_rounded, size: 18),
                      label: Text('Lịch sử (${_history.length})'),
                    ),
                ],
              ),
              const SizedBox(height: 8),
              if (_loadingHistory)
                const Center(
                  child: Padding(
                    padding: EdgeInsets.all(16),
                    child: CircularProgressIndicator(),
                  ),
                )
              else if (_historyError != null && latest == null)
                _Panel(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        _historyError!,
                        style: _body.copyWith(color: _errorText),
                      ),
                      const SizedBox(height: 8),
                      TextButton(
                        onPressed: _loadHistory,
                        child: const Text('Tải lại lịch sử'),
                      ),
                    ],
                  ),
                )
              else if (latest == null)
                const _Panel(
                  child: Text(
                    'Chưa có lần đánh giá nào. Chọn khoảng thời gian rồi bấm '
                    '"Đánh giá tổng hợp".',
                    style: _body,
                  ),
                )
              else
                ProgressReviewView(review: latest, period: period(latest)),
              const SizedBox(height: 24),
              Text('Video trong khoảng này (${inRange.length})', style: _title),
              const SizedBox(height: 8),
              if (inRange.isEmpty)
                _Panel(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Text(
                        'Không có video nào trong khoảng thời gian đã chọn.',
                        style: _body,
                      ),
                      if (_picked != null) ...[
                        const SizedBox(height: 8),
                        TextButton(
                          onPressed: () => setState(() => _picked = null),
                          child: const Text('Xem tất cả video'),
                        ),
                      ],
                    ],
                  ),
                )
              else
                for (final group in groups)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 12),
                    child: _ActivityPanel(childId: widget.childId, group: group),
                  ),
            ],
          ],
            ),
          ),
        ),
      );
  },
);
}

/// One activity's analysed journal entries, newest first.
class _ActivityVideos {
  _ActivityVideos(this.activityId, this.name);
  final String? activityId;
  final String name;
  final entries = <(Map<String, dynamic>, VideoInsight)>[];

  List<String> get usableIds => [
    for (final (_, insight) in entries)
      if (usableInsight(insight)) insight.id,
  ];

  static List<_ActivityVideos> group(List<Map<String, dynamic>> entries) {
    final groups = <String, _ActivityVideos>{};
    for (final entry in entries) {
      final id = entry['activityId'] as String?;
      final group = groups.putIfAbsent(
        id ?? '',
        () => _ActivityVideos(
          id,
          entry['activityName'] as String? ?? 'Hoạt động khác',
        ),
      );
      group.entries.add((
        entry,
        VideoInsight.fromJson(
          Map<String, dynamic>.from(entry['insight'] as Map),
        ),
      ));
    }
    for (final g in groups.values) {
      g.entries.sort(
        (a, b) => (b.$1['date'] as String).compareTo(a.$1['date'] as String),
      );
    }
    // Hoạt động có video mới nhất lên đầu
    return groups.values.toList()..sort(
      (a, b) => (b.entries.first.$1['date'] as String).compareTo(
        a.entries.first.$1['date'] as String,
      ),
    );
  }
}

class _ActivityPanel extends StatelessWidget {
  const _ActivityPanel({required this.childId, required this.group});
  final String childId;
  final _ActivityVideos group;

  @override
  Widget build(BuildContext context) {
    final usable = group.usableIds.length;
    return _Panel(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Expanded(child: Text(group.name, style: _title)),
              const SizedBox(width: 8),
              _StatPill(
                label: '$usable/${group.entries.length} đạt',
                highlight: usable > 0,
              ),
            ],
          ),
          const SizedBox(height: 10),
          for (var i = 0; i < group.entries.length; i++) ...[
            if (i > 0)
              const Divider(height: 1, color: JournalColors.border),
            _VideoRow(
              entry: group.entries[i].$1,
              insight: group.entries[i].$2,
              onTap: () => Navigator.of(context).push<void>(
                MaterialPageRoute(
                  builder: (_) => JournalEditorScreen(
                    childId: childId,
                    entry: group.entries[i].$1,
                  ),
                ),
              ),
            ),
          ],
        ],
      ),
    );
  }
}

class _VideoRow extends StatelessWidget {
  const _VideoRow({
    required this.entry,
    required this.insight,
    required this.onTap,
  });
  final Map<String, dynamic> entry;
  final VideoInsight insight;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final (icon, iconColor, badgeBg, statusLabel, text) = switch (insight) {
      _ when !insight.finished => (
        Icons.hourglass_top_rounded,
        JournalColors.textSecondary,
        JournalColors.background,
        'Đang xem',
        'AI đang xem video…',
      ),
      _ when usableInsight(insight) => (
        Icons.check_circle_outline_rounded,
        JournalColors.primary,
        JournalColors.primarySoft,
        'Đã nhận xét',
        insight.result!.comment.isNotEmpty
            ? insight.result!.comment
            : insight.result!.observations.firstOrNull ?? 'Đã có nhận xét',
      ),
      _ => (
        Icons.videocam_off_outlined,
        _errorText,
        const Color(0xFFFFF4E0),
        'Chưa nhận xét được',
        insight.message ??
            (insight.result?.videoIssue.isNotEmpty ?? false
                ? insight.result!.videoIssue
                : 'AI chưa nhận xét được video này'),
      ),
    };
    return InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(12),
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 10),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Container(
              width: 36,
              height: 36,
              decoration: BoxDecoration(
                color: badgeBg,
                borderRadius: BorderRadius.circular(10),
              ),
              child: Icon(icon, size: 18, color: iconColor),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Wrap(
                    spacing: 8,
                    runSpacing: 4,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    children: [
                      Text(
                        _dateLabel(DateTime.parse(entry['date'] as String)),
                        style: _caption,
                      ),
                      Container(
                        padding: const EdgeInsets.symmetric(
                          horizontal: 7,
                          vertical: 1.5,
                        ),
                        decoration: BoxDecoration(
                          color: badgeBg,
                          borderRadius: BorderRadius.circular(999),
                        ),
                        child: Text(
                          statusLabel,
                          style: TextStyle(
                            fontSize: 11,
                            fontWeight: FontWeight.w600,
                            color: iconColor,
                          ),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 4),
                  Text(
                    text,
                    style: _body,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                  ),
                ],
              ),
            ),
            const Padding(
              padding: EdgeInsets.only(top: 6),
              child: Icon(
                Icons.chevron_right_rounded,
                color: JournalColors.textSecondary,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _StatPill extends StatelessWidget {
  const _StatPill({required this.label, this.highlight = false});
  final String label;
  final bool highlight;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
    decoration: BoxDecoration(
      color: highlight ? JournalColors.primarySoft : JournalColors.background,
      borderRadius: BorderRadius.circular(999),
      border: Border.all(
        color: highlight
            ? JournalColors.primary.withValues(alpha: 0.25)
            : JournalColors.border,
      ),
    ),
    child: Text(
      label,
      style: TextStyle(
        fontSize: 12,
        fontWeight: FontWeight.w600,
        color: highlight ? JournalColors.primary : JournalColors.textSecondary,
      ),
    ),
  );
}

class _Panel extends StatelessWidget {
  const _Panel({required this.child});
  final Widget child;
  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.all(16),
    decoration: BoxDecoration(
      color: JournalColors.surface,
      borderRadius: BorderRadius.circular(20),
      border: Border.all(color: JournalColors.border),
    ),
    child: child,
  );
}
