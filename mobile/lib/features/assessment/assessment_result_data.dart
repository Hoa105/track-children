import 'assessment_models.dart';

List<Map<String, dynamic>> assessmentResultRows(Object? value) =>
    value is List ? value.whereType<Map<String, dynamic>>().toList() : [];

class AssessmentResultData {
  AssessmentResultData._({
    required this.total,
    required this.counts,
    required this.domains,
    required this.skills,
    required this.comment,
    required this.contact,
    required this.reasons,
    required this.preparation,
    required this.observation,
    required this.observationTiming,
    required this.adviceUnavailable,
  });

  final int total;
  final Map<String, int> counts;
  final Map<String, Map<String, int>> domains;
  final List<
    ({Map<String, dynamic> question, Map<String, dynamic> note, String status})
  >
  skills;
  final Map<String, dynamic> comment;
  final String? contact, observation, observationTiming;
  final List<String> reasons, preparation;
  final bool adviceUnavailable;

  static AssessmentResultData? read(AssessmentAttempt attempt) {
    if (!attempt.completed) return null;
    final result = attempt.data['result'];
    if (result is! Map<String, dynamic>) return null;
    final sections = result['sections'];
    if (sections is! Map<String, dynamic>) return null;
    final overview = sections['overview'];
    final questions = attempt.data['questions'];
    final answers = attempt.data['answers'];
    if (overview is! Map || questions is! List || answers is! Map) return null;

    Map<String, int> emptyCounts() => {
      for (final status in assessmentAnswers.keys) status: 0,
    };
    final counts = emptyCounts();
    final domains = <String, Map<String, int>>{};
    final listed = sections['skills_to_note'];
    final notes = {
      if (listed is Map)
        for (final note in assessmentResultRows(listed['all']))
          note['question_id']: note,
    };
    final skills =
        <
          ({
            Map<String, dynamic> question,
            Map<String, dynamic> note,
            String status,
          })
        >[];
    final codes = <String>{};
    for (final question in questions) {
      if (question is! Map<String, dynamic>) return null;
      final kind = question['kind'];
      if (kind != null && kind != 'skill') continue;
      final code = question['code'];
      final domain = question['domain'];
      final status = answers[code];
      if (code is! String ||
          !codes.add(code) ||
          domain is! String ||
          !assessmentDomains.containsKey(domain) ||
          status is! String ||
          !counts.containsKey(status)) {
        return null;
      }
      counts[status] = counts[status]! + 1;
      final domainCounts = domains.putIfAbsent(domain, emptyCounts);
      domainCounts[status] = domainCounts[status]! + 1;
      if (status != 'achieved') {
        skills.add((
          question: question,
          note: notes[code] ?? notes[question['id']] ?? {},
          status: status,
        ));
      }
    }
    if (codes.isEmpty ||
        (overview['total'] != null &&
            (overview['total'] is! int || overview['total'] != codes.length)) ||
        counts.entries.any(
          (entry) =>
              overview[entry.key] is! int || overview[entry.key] != entry.value,
        )) {
      return null;
    }

    final comment = sections['overall_comment'] is Map<String, dynamic>
        ? sections['overall_comment'] as Map<String, dynamic>
        : <String, dynamic>{};
    final next = sections['next_steps'];
    final plan = next is Map ? next['action_plan'] : null;
    final actions = plan is Map ? plan['actions'] : null;
    final adviceItems = next is Map ? next['advice_items'] : null;
    final contactAction = assessmentResultRows(actions)
        .where((row) => row['id'] == 'contact')
        .firstOrNull;
    final contactItem = assessmentResultRows(adviceItems)
        .where((row) => row['advice_key'] == 'ADVICE_CONTACT_HEALTHCARE')
        .firstOrNull;
    final review = comment['professional_review_recommended'];
    final hasContact =
        contactAction != null || contactItem != null || review == true;
    final regression = attempt.data['regression'];
    final concern = attempt.data['caregiver_concern'];
    final rawFlags = result['reported_flags'];
    // Older snapshots and demo data can omit flags. Use saved responses to
    // describe a recommendation already supplied by the result.
    final flags = rawFlags is List
        ? rawFlags.whereType<String>().toSet()
        : {
            if (counts['not_yet']! > 0) 'MILESTONE_NOT_RECORDED',
            if (regression == 'yes') 'SKILL_REGRESSION_REPORTED',
            if (regression == 'unsure') 'REGRESSION_UNCERTAIN',
            if (concern == 'yes') 'CAREGIVER_CONCERN',
          };
    const reasonLabels = {
      'MILESTONE_NOT_RECORDED': 'Có kỹ năng bé chưa làm được.',
      'SKILL_REGRESSION_REPORTED':
          'Ba mẹ ghi nhận bé không còn làm được kỹ năng từng có.',
      'REGRESSION_UNCERTAIN':
          'Ba mẹ chưa chắc bé có mất kỹ năng từng làm được hay không.',
      'CAREGIVER_CONCERN': 'Ba mẹ có lo ngại về sự phát triển của bé.',
    };
    final preparation = assessmentResultRows(actions)
        .where((row) => row['id'] == 'prepare')
        .firstOrNull?['items'];
    final observe = assessmentResultRows(actions)
        .where((row) => row['id'] == 'observe')
        .firstOrNull;
    final contact =
        nonemptyText(contactAction?['body']) ??
        nonemptyText(contactItem?['body_text']);
    final supplementaryValid =
        assessmentRegressionAnswers.containsKey(regression) &&
        const {'yes', 'no'}.contains(concern);

    return AssessmentResultData._(
      total: codes.length,
      counts: counts,
      domains: {
        for (final domain in assessmentDomains.keys)
          if (domains.containsKey(domain)) domain: domains[domain]!,
      },
      skills: skills,
      comment: comment,
      contact: hasContact
          ? contact ?? 'Chưa tải được nội dung khuyến cáo của bài đánh giá này.'
          : null,
      reasons: [
        if (hasContact)
          for (final label in reasonLabels.entries)
            if (flags.contains(label.key)) label.value,
      ],
      preparation: preparation is List
          ? preparation.whereType<String>().toList()
          : [],
      observation: nonemptyText(observe?['body']),
      observationTiming: nonemptyText(
        plan is Map ? plan['observation_timing'] : null,
      ),
      adviceUnavailable:
          !hasContact &&
          (!supplementaryValid ||
              (actions is! List && adviceItems is! List && review != false)),
    );
  }
}

String? nonemptyText(Object? value) =>
    value is String && value.trim().isNotEmpty ? value : null;
