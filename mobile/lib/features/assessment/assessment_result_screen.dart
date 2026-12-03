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
  bool domainsExpanded = false;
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
                          'Mốc ${snapshot.age} tháng · ${assessmentDate(snapshot.data['completed_at'])}',
                    ),
                  if (widget.isDemo) const AssessmentDemoNote(),
                  const SizedBox(height: 20),
                  if (data == null)
                    AssessmentError(
                      message: loadError ?? 'Bài đánh giá chưa có đủ dữ liệu để hiển thị kết quả.',
                      retry: widget.repository == null ? null : _retry,
                    )
                  else ...[
                    _overview(data),
                    if (data.contact != null || data.adviceUnavailable) ...[
                      const SizedBox(height: 20),
                      _recommendation(data),
                    ],
                    const SizedBox(height: 20),
                    _skills(data),
                    if (data.counts['not_yet']! > 0) ...[
                      const SizedBox(height: 20),
                      OutlinedButton.icon(
                        onPressed: () => Navigator.of(context).push(
                          MaterialPageRoute<void>(
                            builder: (_) =>
                                ActivitiesScreen(childId: widget.childId),
                          ),
                        ),
                        icon: const Icon(Icons.extension_outlined),
                        label: const Text('Xem hoạt động hỗ trợ'),
                      ),
                    ],
                  ],
                  const SizedBox(height: 20),
                  const Text(
                    'Kết quả dựa trên các mốc phát triển CDC và thông tin do phụ huynh cung cấp, không thay thế sàng lọc hoặc chẩn đoán chuyên môn.',
                    style: assessmentMuted,
                  ),
                  const SizedBox(height: 16),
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
                  FilledButton(
                    onPressed: _finish,
                    child: const Text('Hoàn tất'),
                  ),
                ],
              ),
      ),
    );
  }

  Widget _overview(AssessmentResultData data) {
    final sources = assessmentResultRows(data.comment['sources']);
    return AssessmentCard(
      title: 'Tổng quan phát triển',
      icon: Icons.donut_small_rounded,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          _AssessmentDonut(counts: data.counts, total: data.total),
          const SizedBox(height: 16),
          _CountLegend(data.counts),
          const SizedBox(height: 16),
          for (final row in assessmentResultRows(data.comment['paragraphs']))
            if (row['id'] != 'scope' || widget.isDemo)
              if (_commentText(row, data) case final String text)
                Padding(
                  padding: const EdgeInsets.only(bottom: 8),
                  child: Text(text, style: assessmentBody),
                ),
          ExpansionTile(
            key: const PageStorageKey('assessment-result-domains'),
            tilePadding: EdgeInsets.zero,
            initiallyExpanded: domainsExpanded,
            onExpansionChanged: (expanded) => domainsExpanded = expanded,
            title: const Text(
              'Kết quả theo từng lĩnh vực',
              style: assessmentBody,
            ),
            children: [
              for (final domain in data.domains.entries)
                Padding(
                  padding: const EdgeInsets.only(bottom: 12),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      AssessmentDomainLabel(domain.key),
                      const SizedBox(height: 6),
                      _CountLegend(domain.value),
                    ],
                  ),
                ),
            ],
          ),
          if (sources.isNotEmpty)
            ExpansionTile(
              key: const PageStorageKey('assessment-result-sources'),
              tilePadding: EdgeInsets.zero,
              title: const Text('Nguồn tham khảo', style: assessmentBody),
              children: [
                for (final source in sources)
                  if (nonemptyText(source['url']) case final String url)
                    ListTile(
                      contentPadding: EdgeInsets.zero,
                      title: Text(
                        nonemptyText(source['organization']) ?? url,
                        style: assessmentBody,
                      ),
                      subtitle: Text(
                        nonemptyText(source['title']) ?? '',
                        style: assessmentMuted,
                      ),
                      trailing: const Icon(Icons.open_in_new_rounded, size: 18),
                      onTap: () => assessmentOpenLink(context, url),
                    ),
              ],
            ),
        ],
      ),
    );
  }

  String? _commentText(Map<String, dynamic> row, AssessmentResultData data) {
    // The descriptive paragraphs below use old labels in saved snapshots.
    // Keep the backend's advice text and the original snapshots intact.
    final unsure = data.counts['not_observed']!;
    return switch (row['id']) {
      'all_unobserved' => 'Tất cả kỹ năng trong bài được chọn Chưa chắc chắn. Ba mẹ có thể quan sát thêm để biết bé đã thực hiện được những kỹ năng nào.',
      'unobserved' =>
        'Ba mẹ ghi nhận bé đã làm được ${data.counts['achieved']} kỹ năng và chọn Chưa chắc chắn ở $unsure kỹ năng.',
      'mixed' =>
        'Ba mẹ ghi nhận ${data.counts['not_yet']} kỹ năng bé chưa làm được và chọn Chưa chắc chắn ở $unsure kỹ năng.',
      'caregiver_concern' => 'Thông tin bổ sung có ghi nhận lo ngại của ba mẹ về sự phát triển của bé.',
      'skills'
          when widget.isDemo && unsure > 0 && data.counts['not_yet'] == 0 =>
        'Ba mẹ đã chọn Chưa chắc chắn ở $unsure kỹ năng. Cần quan sát thêm để biết bé đã thực hiện được những kỹ năng nào.',
      _ => nonemptyText(row['text']),
    };
  }

  Widget _recommendation(AssessmentResultData data) => AssessmentCard(
    title: 'Khuyến cáo',
    icon: Icons.health_and_safety_outlined,
    accent: AssessmentColors.notYet,
    tint: AssessmentColors.notYetSoft,
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (final reason in data.reasons)
          Padding(
            padding: const EdgeInsets.only(bottom: 6),
            child: Text(reason, style: assessmentBody),
          ),
        Text(
          data.contact ??
              'Chưa đủ thông tin để hiển thị khuyến cáo cho bài đánh giá này.',
          style: assessmentBody,
        ),
        if (data.preparation.isNotEmpty) ...[
          const SizedBox(height: 8),
          const Text(
            'Thông tin ba mẹ có thể chuẩn bị khi trao đổi',
            style: assessmentMuted,
          ),
          for (final item in data.preparation)
            Text('• $item', style: assessmentBody),
        ],
      ],
    ),
  );

  Widget _skills(AssessmentResultData data) => AssessmentCard(
    title: 'Các kỹ năng cần chú ý',
    icon: Icons.visibility_outlined,
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (data.skills.isEmpty)
          const Text(
            'Không có kỹ năng cần chú ý dựa trên câu trả lời trong bài đánh giá này.',
            style: assessmentBody,
          ),
        for (final status in ['not_yet', 'not_observed'])
          if (data.counts[status]! > 0) ...[
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 8),
              child: Text(
                '${status == 'not_yet' ? assessmentAnswers[status] : 'Cần quan sát thêm'} (${data.counts[status]})',
                style: assessmentBody.copyWith(fontWeight: FontWeight.w800),
              ),
            ),
            for (final skill in data.skills)
              if (skill.status == status)
                _SkillTile(question: skill.question, note: skill.note),
            if (status == 'not_observed') ...[
              Text(
                data.observation ?? 'Ba mẹ có thể tạo cơ hội để bé thử các kỹ năng này trong sinh hoạt hằng ngày.',
                style: assessmentBody,
              ),
              const SizedBox(height: 8),
              const Text(
                'Nếu bé vẫn chưa thực hiện được hoặc ba mẹ còn lo ngại, hãy trao đổi với bác sĩ.',
                style: assessmentBody,
              ),
              if (data.observationTiming != null || data.contact != null) ...[
                const SizedBox(height: 8),
                Text(
                  data.observationTiming ?? 'Ba mẹ có thể tiếp tục quan sát trong khi sắp xếp trao đổi với bác sĩ.',
                  style: assessmentBody,
                ),
              ],
            ],
          ],
      ],
    ),
  );
}

class _SkillTile extends StatelessWidget {
  const _SkillTile({required this.question, required this.note});
  final Map<String, dynamic> question, note;

  @override
  Widget build(BuildContext context) {
    final rawPayload = question['payload'];
    final payload = rawPayload is Map<String, dynamic>
        ? rawPayload
        : <String, dynamic>{};
    final name =
        nonemptyText(note['skill_name']) ??
        nonemptyText(payload['skill_name']) ??
        nonemptyText(payload['question_vi']) ??
        nonemptyText(payload['prompt']) ??
        'Kỹ năng';
    final guide =
        nonemptyText(note['how_to_observe']) ??
        nonemptyText(payload['instruction_vi']) ??
        nonemptyText(payload['observation_guide']);
    final safety =
        nonemptyText(note['safety_note']) ??
        nonemptyText(payload['safety_note']);
    final title = Text(name, style: assessmentBody);
    final domain = AssessmentDomainLabel(question['domain'] as String?);
    final media = payload['media'];
    if (guide == null &&
        safety == null &&
        (media == null || (media is List && media.isEmpty))) {
      return Padding(
        padding: const EdgeInsets.symmetric(vertical: 8),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [title, const SizedBox(height: 4), domain],
        ),
      );
    }
    return ExpansionTile(
      key: PageStorageKey('assessment-result-skill-${question['code']}'),
      tilePadding: EdgeInsets.zero,
      title: title,
      subtitle: Align(alignment: Alignment.centerLeft, child: domain),
      expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (guide != null) Text(guide, style: assessmentBody),
        if (safety != null) Text(safety, style: assessmentMuted),
        ...assessmentMedia(payload),
        const SizedBox(height: 8),
      ],
    );
  }
}

const _countColors = {
  'achieved': AssessmentColors.achieved,
  'not_yet': AssessmentColors.notYet,
  'not_observed': AssessmentColors.notObserved,
};

class _CountLegend extends StatelessWidget {
  const _CountLegend(this.counts);
  final Map<String, int> counts;

  @override
  Widget build(BuildContext context) => Wrap(
    spacing: 16,
    runSpacing: 6,
    children: [
      for (final entry in assessmentAnswers.entries)
        Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(Icons.circle, size: 10, color: _countColors[entry.key]),
            const SizedBox(width: 6),
            Flexible(
              child: Text(
                '${entry.value} · ${counts[entry.key]}',
                style: assessmentBody,
              ),
            ),
          ],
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
    final achieved = counts['achieved'];
    final label = assessmentAnswers['achieved']!;
    return Semantics(
      image: true,
      label: '$label $achieved trên $total kỹ năng',
      child: ExcludeSemantics(
        child: Center(
          child: SizedBox.square(
            dimension: 176,
            child: CustomPaint(
              painter: _DonutPainter(counts, total),
              child: Padding(
                padding: const EdgeInsets.all(24),
                child: Center(
                  child: FittedBox(
                    fit: BoxFit.scaleDown,
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Text(
                          '$achieved / $total',
                          textAlign: TextAlign.center,
                          style: assessmentBody.copyWith(
                            fontSize: 20,
                            fontWeight: FontWeight.w800,
                          ),
                        ),
                        Text(
                          label,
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
  bool shouldRepaint(_DonutPainter oldDelegate) => counts.entries.any(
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
    appBar: assessmentAppBar('Đáp án · ${attempt.age} tháng'),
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
