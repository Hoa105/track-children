import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:track_children/features/activities/activities_screen.dart';
import 'package:track_children/features/assessment/assessment_models.dart';
import 'package:track_children/features/assessment/assessment_result_data.dart';
import 'package:track_children/features/assessment/assessment_result_screen.dart';
import 'package:track_children/services/demo_store.dart';

import 'assessment_test.dart' show FakeAssessmentRepository;

AssessmentAttempt resultFixture({
  String status = 'not_observed',
  String? regression = 'no',
  String? concern = 'no',
  bool contact = false,
  List<String> flags = const [],
}) {
  final repo = FakeAssessmentRepository();
  return AssessmentAttempt({
    'id': 'stored-assessment',
    'age_months': 12,
    'status': 'completed',
    'completed_at': '2026-11-06T09:30:00',
    'regression': regression,
    'caregiver_concern': concern,
    'questions': [
      ...repo.questions,
      {'kind': 'supplementary', 'code': 'supplementary'},
    ],
    'answers': {'q0': status, 'q1': 'achieved', 'supplementary': 'yes'},
    'result': {
      'reported_flags': flags,
      'sections': {
        'overview': {
          'total': 2,
          for (final key in assessmentAnswers.keys)
            key: (status == key ? 1 : 0) + (key == 'achieved' ? 1 : 0),
        },
        'overall_comment': {'professional_review_recommended': contact},
        'next_steps': {
          'action_plan': {
            'actions': [
              if (contact)
                {'id': 'contact', 'body': 'Nội dung khuyến cáo từ máy chủ.'},
            ],
          },
        },
      },
    },
  });
}

void main() {
  const expectations = [
    ('no', 'no', <String>[]),
    ('no', 'yes', ['CAREGIVER_CONCERN']),
    ('yes', 'no', ['SKILL_REGRESSION_REPORTED']),
    ('yes', 'yes', ['SKILL_REGRESSION_REPORTED', 'CAREGIVER_CONCERN']),
    ('unsure', 'no', ['REGRESSION_UNCERTAIN']),
    ('unsure', 'yes', ['REGRESSION_UNCERTAIN', 'CAREGIVER_CONCERN']),
  ];
  const reasonText = {
    'CAREGIVER_CONCERN': 'Ba mẹ có lo ngại về sự phát triển của bé.',
    'SKILL_REGRESSION_REPORTED':
        'Ba mẹ ghi nhận bé không còn làm được kỹ năng từng có.',
    'REGRESSION_UNCERTAIN':
        'Ba mẹ chưa chắc bé có mất kỹ năng từng làm được hay không.',
    'MILESTONE_NOT_RECORDED': 'Có kỹ năng bé chưa làm được.',
  };
  for (final (regression, concern, signals) in expectations) {
    for (final status in ['not_observed', 'not_yet']) {
      test('backend result fixture: $regression / $concern / $status', () {
        final flags = [
          ...signals,
          if (status == 'not_yet') 'MILESTONE_NOT_RECORDED',
          if (status == 'not_observed') 'OBSERVATION_INCOMPLETE',
        ];
        final expectedReasons = flags.where(reasonText.containsKey);
        final fixture = resultFixture(
          status: status,
          regression: regression,
          concern: concern,
          contact: expectedReasons.isNotEmpty,
          flags: flags,
        );
        final view = AssessmentResultData.read(fixture)!;
        expect(view.contact != null, expectedReasons.isNotEmpty);
        expect(
          view.reasons,
          unorderedEquals(expectedReasons.map((flag) => reasonText[flag])),
        );
        expect(view.adviceUnavailable, isFalse);
        expect(view.total, 2);
        expect(view.skills.single.status, status);
        expect(view.domains['gross_motor']![status], 1);
      });
    }
  }

  test('missing supplementary data is presented as unavailable', () {
    final view = AssessmentResultData.read(resultFixture(regression: null))!;
    expect(view.adviceUnavailable, isTrue);
    expect(
      AssessmentResultData.read(
        AssessmentAttempt({...resultFixture().data, 'questions': []}),
      ),
      isNull,
    );
  });

  testWidgets(
    'historical result can retry the request and keeps its original milestone',
    (tester) async {
      final repo = FakeAssessmentRepository()
        ..row = resultFixture().data
        ..failLoad = true;
      await tester.pumpWidget(
        MaterialApp(
          home: AssessmentResultScreen.load(
            childId: 'child_an',
            attemptId: 'stored-assessment',
            isDemo: false,
            repository: repo,
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Chưa tải được kết quả đánh giá.'), findsOneWidget);
      repo.failLoad = false;
      await tester.tap(find.text('Thử lại'));
      await tester.pumpAndSettle();
      expect(find.text('Mốc 12 tháng · 06/11/2026'), findsOneWidget);
      expect(find.text('1 / 2'), findsOneWidget);
      expect(repo.starts, 0);
    },
  );

  testWidgets(
    'observation stays separate from recommendations and the activity library link',
    (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          home: AssessmentResultScreen(
            childId: 'child_an',
            attempt: resultFixture(),
            isDemo: false,
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('1 / 2'), findsOneWidget);
      final breakdown = find.text('Kết quả theo từng lĩnh vực');
      await tester.scrollUntilVisible(breakdown, 250);
      await tester.tap(breakdown);
      await tester.pumpAndSettle();
      final observation = find.text('Cần quan sát thêm (1)');
      await tester.scrollUntilVisible(observation, 250);
      expect(observation, findsOneWidget);
      expect(find.text('Khuyến cáo'), findsNothing);
      await tester.scrollUntilVisible(find.text('Hoàn tất'), 200);
      expect(find.text('Xem hoạt động hỗ trợ'), findsNothing);
    },
  );

  testWidgets('result opens the activity library for the assessed child', (
    tester,
  ) async {
    SharedPreferences.setMockInitialValues({});
    DemoStore.resetInstanceForTesting();
    await DemoStore.instance.login(DemoStore.demoEmail, DemoStore.password);
    await tester.pumpWidget(
      MaterialApp(
        home: AssessmentResultScreen(
          childId: 'child_an',
          attempt: resultFixture(status: 'not_yet'),
          isDemo: true,
        ),
      ),
    );
    await tester.pumpAndSettle();
    final button = find.text('Xem hoạt động hỗ trợ');
    await tester.scrollUntilVisible(button, 220);
    await tester.pumpAndSettle();
    final scroll = tester.state<ScrollableState>(find.byType(Scrollable));
    final offset = scroll.position.pixels;
    await tester.tap(button);
    await tester.pumpAndSettle();
    final page = tester.widget<ActivitiesScreen>(find.byType(ActivitiesScreen));
    expect(page.childId, 'child_an');
    expect(find.text('Cùng bé khám phá'), findsOneWidget);
    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(button.hitTestable(), findsOneWidget);
    expect(scroll.position.pixels, closeTo(offset, 1));
  });
}
