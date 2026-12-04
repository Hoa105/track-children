import 'assessment_models.dart';

List<Map<String, dynamic>> assessmentResultRows(Object? value) =>
    value is List ? value.whereType<Map<String, dynamic>>().toList() : [];

typedef AssessmentResultSkill = ({
  Map<String, dynamic> question,
  Map<String, dynamic> note,
  String status,
});

class AssessmentResultData {
  AssessmentResultData._({
    required this.total,
    required this.counts,
    required this.skills,
    required this.recommendation,
  });

  final int total;
  final Map<String, int> counts;
  final List<AssessmentResultSkill> skills;
  final AssessmentRecommendation? recommendation;

  bool get allAchieved => counts['achieved'] == total;

  Map<String, List<AssessmentResultSkill>> skillsByDomain(String status) {
    final grouped = <String, List<AssessmentResultSkill>>{};
    for (final skill in skills) {
      if (skill.status != status) continue;
      grouped
          .putIfAbsent(skill.question['domain'] as String, () => [])
          .add(skill);
    }
    return {
      for (final domain in assessmentDomains.keys) domain: ?grouped[domain],
    };
  }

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
    final listed = sections['skills_to_note'];
    final notes = {
      if (listed is Map)
        for (final note in assessmentResultRows(listed['all']))
          note['question_id']: note,
    };
    final skills = <AssessmentResultSkill>[];
    final codes = <String>{};
    for (final question in questions) {
      if (question is! Map<String, dynamic>) return null;
      final kind = question['kind'];
      if (kind != null && kind != 'skill') continue;
      final code = question['code'];
      final domain = question['domain'];
      final status = answers[code];
      if (code is! String ||
          code.isEmpty ||
          !codes.add(code) ||
          domain is! String ||
          !assessmentDomains.containsKey(domain) ||
          status is! String ||
          !counts.containsKey(status)) {
        return null;
      }
      counts[status] = counts[status]! + 1;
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

    return AssessmentResultData._(
      total: codes.length,
      counts: counts,
      skills: skills,
      recommendation: AssessmentRecommendation.read(result['recommendation']),
    );
  }
}

String? nonemptyText(Object? value) =>
    value is String && value.trim().isNotEmpty ? value : null;

class AssessmentRecommendation {
  const AssessmentRecommendation({
    required this.title,
    required this.reasons,
    required this.professionalAdvice,
    required this.observationAdvice,
    required this.preparationTitle,
    required this.preparation,
  });

  final String title;
  final List<String> reasons, preparation;
  final String? professionalAdvice, observationAdvice, preparationTitle;

  static AssessmentRecommendation? read(Object? value) {
    if (value is! Map<String, dynamic>) return null;
    final title = nonemptyText(value['title']);
    if (title == null) return null;
    List<String> lines(Object? value) =>
        value is List ? value.whereType<String>().toList() : [];

    return AssessmentRecommendation(
      title: title,
      reasons: lines(value['reasons']),
      professionalAdvice: nonemptyText(value['professional_advice']),
      observationAdvice: nonemptyText(value['observation_advice']),
      preparationTitle: nonemptyText(value['preparation_title']),
      preparation: lines(value['preparation']),
    );
  }
}
