import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../../app_colors.dart';
import '../activities/activities_screen.dart';
import 'assessment_models.dart';
import 'assessment_repository.dart';
import 'assessment_result_data.dart';
import 'assessment_widgets.dart';

class AssessmentResultScreen extends StatefulWidget {
  const AssessmentResultScreen({
    super.key,
    required this.childId,
    required this.attempt,
    required this.isDemo,
    this.repository,
  }) : assert(attempt != null),
       attemptId = null;

  const AssessmentResultScreen.load({
    super.key,
    required this.childId,
    required this.attemptId,
    required this.isDemo,
    required this.repository,
  }) : assert(attemptId != null && repository != null),
       attempt = null;

  final String childId;
  final AssessmentAttempt? attempt;
  final String? attemptId;
  final bool isDemo;
  final AssessmentRepository? repository;

  @override
  State<AssessmentResultScreen> createState() => _AssessmentResultScreenState();
}

class _AssessmentResultScreenState extends State<AssessmentResultScreen> {
  late AssessmentAttempt? attempt = widget.attempt;
  bool loading = false;
  bool leaving = false;
  String? loadError;

  @override
  void initState() {
    super.initState();
    if (attempt == null) _retry();
  }

  Future<void> _retry() async {
    final repository = widget.repository;
    if (repository == null || loading) return;
    setState(() {
      loading = true;
      loadError = null;
    });
    try {
      final fresh = await repository.load(
        widget.childId,
        attempt?.id ?? widget.attemptId!,
      );
      if (mounted) setState(() => attempt = fresh);
    } catch (_) {
      if (mounted) {
        setState(() => loadError = 'Chưa tải được kết quả đánh giá.');
      }
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  void _finish() {
    if (leaving) return;
    leaving = Navigator.of(context).canPop();
    if (leaving) Navigator.of(context).pop();
  }

  @override
  Widget build(BuildContext context) {
    final snapshot = attempt;
    final data = snapshot == null ? null : AssessmentResultData.read(snapshot);
    return AssessmentScaffold(
      backgroundColor: AssessmentColors.background,
      appBar: assessmentAppBar('Kết quả đánh giá'),
      body: SafeArea(
        top: false,
        child: loading
            ? const Center(child: CircularProgressIndicator())
            : ListView(
                key: PageStorageKey(
                  'assessment-result-${snapshot?.id ?? widget.attemptId}',
                ),
                padding: const EdgeInsets.fromLTRB(16, 8, 16, 32),
                children: [
                  if (snapshot != null)
                    AssessmentChildHeader(
                      childId: widget.childId,
                      subtitle:
                          'Mốc ${snapshot.age} tháng (${assessmentDate(snapshot.data['completed_at'])})',
                    ),
                  if (widget.isDemo) const AssessmentDemoNote(),
                  const SizedBox(height: 20),
                  if (data == null)
                    AssessmentCard(
                      title: 'Tổng quan',
                      child: AssessmentError(
                        message: loadError ?? 'Bài đánh giá chưa có đủ dữ liệu để hiển thị kết quả.',
                        retry: widget.repository == null ? null : _retry,
                      ),
                    )
                  else
                    _overview(data),
                  if ((data?.counts['not_observed'] ?? 0) > 0) ...[
                    const SizedBox(height: 20),
                    const AssessmentCard(
                      title: 'Hướng dẫn quan sát thêm',
                      icon: Icons.visibility_outlined,
                      accent: AssessmentColors.notObserved,
                      tint: AssessmentColors.notObservedSoft,
                      child: Text(
                        'Với những kỹ năng chưa chắc chắn, ba mẹ có thể quan sát thêm khi bé vui chơi, giao tiếp và sinh hoạt hằng ngày hoặc trao đổi với người cùng chăm sóc bé. Khi có thêm thông tin, ba mẹ có thể thực hiện lại bài đánh giá.',
                        style: assessmentBody,
                      ),
                    ),
                  ],
                  if (snapshot?.completed == true) ...[
                    const SizedBox(height: 20),
                    _activitySuggestion(data),
                  ],
                  if (data?.recommendation case final recommendation?) ...[
                    const SizedBox(height: 20),
                    _recommendation(recommendation),
                  ],
                  const SizedBox(height: 20),
                  if (data != null && snapshot != null) ...[
                    OutlinedButton(
                      onPressed: () => Navigator.push(
                        context,
                        MaterialPageRoute<void>(
                          builder: (_) => AssessmentAnswersScreen(
                            attempt: snapshot,
                            isDemo: widget.isDemo,
                          ),
                        ),
                      ),
                      child: const Text('Xem lại đáp án'),
                    ),
                    const SizedBox(height: 8),
                  ],
                  TextButton(onPressed: _finish, child: const Text('Hoàn tất')),
                  _disclaimer(),
                ],
              ),
      ),
    );
  }

  Widget _overview(AssessmentResultData data) {
    return AssessmentCard(
      title: 'Tổng quan',
      icon: Icons.donut_small_rounded,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          LayoutBuilder(
            builder: (context, constraints) {
              final chart = _AssessmentDonut(
                counts: data.counts,
                total: data.total,
              );
              final legend = _CountLegend(data.counts);
              final textScale = MediaQuery.textScalerOf(context).scale(14);
              if (constraints.maxWidth < 288 || textScale > 18) {
                return Column(
                  children: [chart, const SizedBox(height: 16), legend],
                );
              }
              return Row(
                children: [
                  chart,
                  const SizedBox(width: 18),
                  Expanded(child: legend),
                ],
              );
            },
          ),
          if (data.allAchieved) ...[
            const SizedBox(height: 18),
            const Text(
              'Ở lần đánh giá này, ba mẹ ghi nhận bé đã thực hiện được tất cả các kỹ năng trong bài đánh giá.',
              style: assessmentBody,
            ),
          ],
          for (final (status, title) in [
            ('not_yet', 'Kỹ năng chưa làm được'),
            ('not_observed', 'Kỹ năng cần quan sát thêm'),
          ])
            if (data.counts[status]! > 0) ...[
              const SizedBox(height: 18),
              const Divider(height: 1, color: AssessmentColors.cardBorder),
              const SizedBox(height: 14),
              Text(
                '$title (${data.counts[status]})',
                style: assessmentBody.copyWith(fontWeight: FontWeight.w800),
              ),
              for (final domain in data.skillsByDomain(status).entries) ...[
                const SizedBox(height: 12),
                AssessmentDomainLabel(domain.key),
                const SizedBox(height: 4),
                for (final skill in domain.value) _SkillTile(skill),
              ],
            ],
        ],
      ),
    );
  }

  Widget _activitySuggestion(AssessmentResultData? data) => AssessmentCard(
    title: 'Gợi ý nho nhỏ',
    icon: Icons.extension_outlined,
    featured: true,
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          data?.allAchieved == true
              ? 'Ba mẹ có thể tiếp tục cùng bé vui chơi, khám phá và trải nghiệm những hoạt động phù hợp với độ tuổi để hỗ trợ bé phát triển mỗi ngày.'
              : 'Ba mẹ có thể tham khảo một số hoạt động phù hợp để cùng bé vui chơi, trải nghiệm và luyện tập cải thiện các kỹ năng trong sinh hoạt hằng ngày.',
          style: assessmentBody,
        ),
        const SizedBox(height: 16),
        FilledButton.icon(
          onPressed: () => Navigator.of(context).push(
            MaterialPageRoute<void>(
              builder: (_) => ActivitiesScreen(childId: widget.childId),
            ),
          ),
          icon: const Icon(Icons.chevron_right_rounded),
          iconAlignment: IconAlignment.end,
          label: const Text(
            'Xem hoạt động hỗ trợ',
            textAlign: TextAlign.center,
          ),
        ),
      ],
    ),
  );

  Widget _disclaimer() => const Padding(
    padding: EdgeInsets.only(top: 12),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Icon(
          Icons.info_outline_rounded,
          size: 18,
          color: AssessmentColors.textSecondary,
        ),
        SizedBox(width: 8),
        Expanded(
          child: Text(
            'Kết quả đánh giá dựa trên các mốc phát triển của CDC và thông tin do ba mẹ cung cấp, mang tính tham khảo, không thay thế việc sàng lọc phát triển hoặc chẩn đoán của người có chuyên môn.',
            style: TextStyle(
              fontSize: 13,
              height: 1.5,
              color: AssessmentColors.textSecondary,
            ),
          ),
        ),
      ],
    ),
  );

  Widget _recommendation(AssessmentRecommendation data) => AssessmentCard(
    title: data.title,
    icon: Icons.info_outline_rounded,
    accent: data.professionalAdvice != null
        ? AssessmentColors.notYet
        : AssessmentColors.notObserved,
    tint: data.professionalAdvice != null
        ? AssessmentColors.notYetSoft
        : AssessmentColors.notObservedSoft,
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (final reason in data.reasons)
          Padding(
            padding: const EdgeInsets.only(bottom: 6),
            child: Text(reason, style: assessmentBody),
          ),
        if (data.professionalAdvice case final String advice)
          Text(advice, style: assessmentBody),
        if (data.observationAdvice case final String advice) ...[
          if (data.professionalAdvice != null) const SizedBox(height: 8),
          Text(advice, style: assessmentBody),
        ],
        if (data.preparation.isNotEmpty) ...[
          const SizedBox(height: 8),
          if (data.preparationTitle case final String title)
            Text(title, style: assessmentMuted),
          for (final item in data.preparation)
            Text('• $item', style: assessmentBody),
        ],
      ],
    ),
  );
}

class _SkillTile extends StatelessWidget {
  const _SkillTile(this.skill);
  final AssessmentResultSkill skill;

  @override
  Widget build(BuildContext context) {
    final (question: question, note: note, status: status) = skill;
    final raw = question['payload'];
    final payload = raw is Map<String, dynamic> ? raw : <String, dynamic>{};
    final milestone =
        nonemptyText(payload['question_vi']) ??
        nonemptyText(payload['prompt']) ??
        nonemptyText(note['skill_name']) ??
        nonemptyText(payload['skill_name']) ??
        'Kỹ năng';
    final details = {
      for (final value in [
        payload['description_vi'],
        note['comment'] ?? payload['${status}_comment'],
        payload['instruction_vi'],
        note['how_to_observe'],
        payload['observation_guide'],
        payload['explanation_vi'],
        payload['example_vi'],
      ])
        if (nonemptyText(value) case final String text)
          if (text != milestone) text,
    };
    final safety =
        nonemptyText(note['safety_note']) ??
        nonemptyText(payload['safety_note']);
    final media = assessmentMedia(payload);
    return ExpansionTile(
      key: PageStorageKey('assessment-result-skill-${question['code']}'),
      tilePadding: EdgeInsets.zero,
      childrenPadding: const EdgeInsets.only(bottom: 12),
      shape: const Border(),
      collapsedShape: const Border(),
      title: Text(milestone, style: assessmentBody),
      expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (final text in details)
          Padding(
            padding: const EdgeInsets.only(bottom: 6),
            child: Text(text, style: assessmentBody),
          ),
        if (safety != null && !details.contains(safety))
          Text(safety, style: assessmentMuted),
        ...media,
      ],
    );
  }
}

const _countColors = {
  'achieved': Color(0xFF88B572),
  'not_yet': Color(0xFFDDB164),
  'not_observed': Color(0xFF859DA9),
};

class _CountLegend extends StatelessWidget {
  const _CountLegend(this.counts);
  final Map<String, int> counts;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      for (final entry in assessmentAnswers.entries)
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 5),
          child: Row(
            children: [
              ExcludeSemantics(
                child: Icon(
                  Icons.circle,
                  size: 9,
                  color: _countColors[entry.key],
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  '${entry.value} (${counts[entry.key]})',
                  style: assessmentBody.copyWith(fontSize: 14),
                ),
              ),
            ],
          ),
        ),
    ],
  );
}

class _AssessmentDonut extends StatelessWidget {
  const _AssessmentDonut({required this.counts, required this.total});
  final Map<String, int> counts;
  final int total;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      image: true,
      label: 'Tổng số kỹ năng trong bài đánh giá: $total',
      child: ExcludeSemantics(
        child: Center(
          child: SizedBox.square(
            dimension: 132,
            child: CustomPaint(
              painter: _DonutPainter(counts, total),
              child: Padding(
                padding: const EdgeInsets.all(18),
                child: Center(
                  child: FittedBox(
                    fit: BoxFit.scaleDown,
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Text(
                          '$total',
                          textAlign: TextAlign.center,
                          style: assessmentBody.copyWith(
                            fontSize: 28,
                            height: 1.1,
                            fontWeight: FontWeight.w800,
                          ),
                        ),
                        const Text(
                          'Kỹ năng',
                          textAlign: TextAlign.center,
                          style: assessmentMuted,
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _DonutPainter extends CustomPainter {
  const _DonutPainter(this.counts, this.total);
  final Map<String, int> counts;
  final int total;

  @override
  void paint(Canvas canvas, Size size) {
    const stroke = 14.0;
    final ring = Rect.fromCircle(
      center: size.center(Offset.zero),
      radius: (size.shortestSide - stroke) / 2,
    );
    final paint = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = stroke;
    var start = -math.pi / 2;
    for (final entry in _countColors.entries) {
      final sweep = 2 * math.pi * counts[entry.key]! / total;
      if (sweep == 0) continue;
      canvas.drawArc(ring, start, sweep, false, paint..color = entry.value);
      start += sweep;
    }
  }

  @override
  bool shouldRepaint(_DonutPainter oldDelegate) =>
      total != oldDelegate.total ||
      counts.entries.any(
        (entry) => oldDelegate.counts[entry.key] != entry.value,
      );
}

class AssessmentAnswersScreen extends StatelessWidget {
  const AssessmentAnswersScreen({
    super.key,
    required this.attempt,
    required this.isDemo,
  });
  final AssessmentAttempt attempt;
  final bool isDemo;
  @override
  Widget build(BuildContext context) => AssessmentScaffold(
    backgroundColor: AssessmentColors.background,
    appBar: assessmentAppBar('Đáp án mốc ${attempt.age} tháng'),
    body: SafeArea(
      top: false,
      child: ListView(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 32),
        children: [
          if (isDemo) const AssessmentDemoNote(),
          AssessmentCard(
            featured: true,
            icon: Icons.lock_outline_rounded,
            child: Text(
              attempt.completed ? 'Đáp án và nội dung tại thời điểm làm bài.' : 'Bài dở ở mốc cũ được giữ để xem. Không cần làm bù; hãy làm bài ở mốc hiện tại.',
              style: assessmentMuted,
            ),
          ),
          const SizedBox(height: 16),
          for (final q in attempt.questions.where(
            (q) => q['kind'] == null || q['kind'] == 'skill',
          ))
            Padding(
              padding: const EdgeInsets.only(bottom: 12),
              child: AssessmentCard(
                title:
                    q['payload']['question_vi'] ??
                    q['payload']['prompt'] ??
                    'Câu hỏi',
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    AssessmentDomainLabel(q['domain'] as String?),
                    const SizedBox(height: 10),
                    AssessmentPill(
                      assessmentAnswers[attempt.answers[q['code']]] ??
                          'Chưa trả lời',
                      neutral: !attempt.answers.containsKey(q['code']),
                    ),
                    const SizedBox(height: 12),
                    Text(
                      q['payload']['instruction_vi'] ?? '',
                      style: assessmentBody,
                    ),
                    ...assessmentMedia(assessmentMap(q['payload'])),
                  ],
                ),
              ),
            ),
          AssessmentCard(
            title: 'Thông tin bổ sung',
            icon: Icons.chat_bubble_outline_rounded,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Mất kỹ năng: ${assessmentRegressionAnswers[attempt.regression] ?? 'Chưa trả lời'}',
                  style: assessmentBody,
                ),
                Text(
                  'Lo ngại về phát triển: ${switch (attempt.concern) {
                    'yes' => 'Có',
                    'no' => 'Không',
                    _ => 'Chưa trả lời',
                  }}',
                  style: assessmentBody,
                ),
              ],
            ),
          ),
        ],
      ),
    ),
  );
}
