import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:track_children/features/activities/activity_journal_screen.dart';
import 'package:track_children/features/activities/activities_screen.dart';
import 'package:track_children/features/assessment/assessment_models.dart';
import 'package:track_children/features/assessment/assessment_result_data.dart';
import 'package:track_children/features/assessment/assessment_result_screen.dart';
import 'package:track_children/features/assessment/assessment_video.dart';
import 'package:track_children/services/demo_store.dart';

import 'assessment_test.dart' show FakeAssessmentRepository;

AssessmentAttempt resultFixture({
  String status = 'not_observed',
  String secondStatus = 'achieved',
  String? regression = 'no',
  String? concern = 'no',
  bool contact = false,
  Map<String, dynamic>? recommendation,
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
    'answers': {'q0': status, 'q1': secondStatus, 'supplementary': 'yes'},
    'result': {
      'recommendation':
          recommendation ??
          (status == 'not_observed'
              ? {
                  'title': 'Khuyến cáo',
                  'observation_advice':
                      'Ba mẹ có thể quan sát thêm các kỹ năng chưa chắc chắn.',
                }
              : null),
      'sections': {
        'overview': {
          'total': 2,
          for (final key in assessmentAnswers.keys)
            key: (status == key ? 1 : 0) + (key == secondStatus ? 1 : 0),
        },
        'overall_comment': {
          'professional_review_recommended': contact,
          'sources': [
            {'organization': 'CDC', 'url': 'https://example.test/assessment'},
          ],
        },
      },
    },
  });
}

void main() {
  test(
    'reads the saved recommendation and displays the supplied text verbatim',
    () {
      final view = AssessmentResultData.read(
        resultFixture(
          status: 'not_yet',
          secondStatus: 'not_observed',
          regression: null,
          concern: null,
          recommendation: {
            'title': 'Tiêu đề đã lưu',
            'reasons': ['Lý do từ kết quả đã lưu.'],
            'professional_advice': 'Nội dung trao đổi đã lưu.',
            'observation_advice': 'Nội dung quan sát đã lưu.',
            'preparation_title': 'Tiêu đề chuẩn bị đã lưu',
            'preparation': ['Ghi chú đã lưu.'],
          },
        ),
      )!;
      final recommendation = view.recommendation!;
      expect(recommendation.title, 'Tiêu đề đã lưu');
      expect(recommendation.reasons, ['Lý do từ kết quả đã lưu.']);
      expect(recommendation.professionalAdvice, 'Nội dung trao đổi đã lưu.');
      expect(recommendation.observationAdvice, 'Nội dung quan sát đã lưu.');
      expect(recommendation.preparationTitle, 'Tiêu đề chuẩn bị đã lưu');
      expect(recommendation.preparation, ['Ghi chú đã lưu.']);
      expect(view.counts['not_yet'], 1);
      expect(view.skills.map((skill) => skill.status), [
        'not_yet',
        'not_observed',
      ]);
    },
  );

  test('a null recommendation remains hidden for any answers', () {
    final fixture = resultFixture(
      status: 'not_yet',
      regression: 'yes',
      concern: 'yes',
    );
    expect(AssessmentResultData.read(fixture)!.recommendation, isNull);
    expect(
      AssessmentResultData.read(
        AssessmentAttempt({...fixture.data, 'questions': []}),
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
      expect(find.text('Mốc 12 tháng (06/11/2026)'), findsOneWidget);
      expect(find.text('2'), findsOneWidget);
      expect(find.text('Chưa chắc chắn (1)'), findsOneWidget);
      expect(repo.starts, 0);
    },
  );

  testWidgets(
    'uncertainty alone displays observation advice without professional advice',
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
      expect(find.text('2'), findsOneWidget);
      expect(find.text('Kỹ năng cần quan sát thêm (1)'), findsOneWidget);
      final guidance = find.text('Hướng dẫn quan sát thêm');
      await tester.scrollUntilVisible(guidance, 200);
      expect(find.textContaining('Khi có thêm thông tin'), findsOneWidget);
      final button = find.text('Xem hoạt động hỗ trợ');
      await tester.scrollUntilVisible(button, 160);
      expect(button.hitTestable(), findsOneWidget);
      await tester.scrollUntilVisible(find.text('Khuyến cáo'), 250);
      expect(find.text('Khuyến cáo'), findsOneWidget);
      expect(find.textContaining('Ba mẹ có thể quan sát thêm'), findsOneWidget);
      expect(find.textContaining('trao đổi với bác sĩ'), findsNothing);
    },
  );

  testWidgets('chart counts 13 skills and excludes supplementary answers', (
    tester,
  ) async {
    final fixture = resultFixture();
    final questions = [
      for (var i = 0; i < 13; i++)
        {
          'code': 'skill$i',
          'domain': 'gross_motor',
          'payload': {'question_vi': 'Câu hỏi $i'},
        },
      {'kind': 'supplementary', 'code': 'caregiver_concern'},
    ];
    final attempt = AssessmentAttempt({
      ...fixture.data,
      'questions': questions,
      'answers': {
        for (var i = 0; i < 13; i++)
          'skill$i': i < 9
              ? 'achieved'
              : i < 12
              ? 'not_yet'
              : 'not_observed',
        'caregiver_concern': 'yes',
      },
      'result': {
        'sections': {
          'overview': {
            'total': 13,
            'achieved': 9,
            'not_yet': 3,
            'not_observed': 1,
          },
        },
      },
    });
    await tester.pumpWidget(
      MaterialApp(
        home: AssessmentResultScreen(
          childId: 'child_an',
          attempt: attempt,
          isDemo: false,
        ),
      ),
    );
    for (final text in [
      '13',
      'Kỹ năng',
      'Đã làm được (9)',
      'Chưa làm được (3)',
      'Chưa chắc chắn (1)',
    ]) {
      expect(find.text(text), findsOneWidget);
    }
  });

  testWidgets('all achieved still offers activities and hides empty sections', (
    tester,
  ) async {
    await tester.pumpWidget(
      MaterialApp(
        home: AssessmentResultScreen(
          childId: 'child_an',
          attempt: resultFixture(status: 'achieved'),
          isDemo: false,
        ),
      ),
    );
    expect(find.text('Chưa làm được (0)'), findsOneWidget);
    expect(find.text('Chưa chắc chắn (0)'), findsOneWidget);
    expect(find.textContaining('bé đã thực hiện được tất cả'), findsOneWidget);
    final button = find.text('Xem hoạt động hỗ trợ');
    await tester.scrollUntilVisible(button, 160);
    await tester.ensureVisible(button);
    await tester.pumpAndSettle();
    expect(button.hitTestable(), findsOneWidget);
    expect(find.textContaining('phù hợp với độ tuổi'), findsOneWidget);
    await tester.scrollUntilVisible(
      find.textContaining('mang tính tham khảo'),
      180,
    );
    expect(find.textContaining('mang tính tham khảo'), findsOneWidget);
    for (final text in [
      'Nguồn tham khảo',
      'Hướng dẫn quan sát thêm',
      'Khuyến cáo',
      'Kỹ năng chưa làm được (0)',
      'Kỹ năng cần quan sát thêm (0)',
    ]) {
      expect(find.text(text), findsNothing);
    }
  });

  testWidgets(
    'incomplete result shows an error and no chart or achieved summary',
    (tester) async {
      final fixture = resultFixture(status: 'achieved');
      await tester.pumpWidget(
        MaterialApp(
          home: AssessmentResultScreen(
            childId: 'child_an',
            attempt: AssessmentAttempt({...fixture.data, 'questions': []}),
            isDemo: false,
          ),
        ),
      );
      expect(find.text('Tổng quan'), findsOneWidget);
      expect(find.textContaining('chưa có đủ dữ liệu'), findsOneWidget);
      expect(find.textContaining('bé đã thực hiện được tất cả'), findsNothing);
      expect(find.text('Đã làm được (2)'), findsNothing);
    },
  );

  testWidgets(
    'skills are grouped and independently expandable with optional media',
    (tester) async {
      tester.view.devicePixelRatio = 1;
      tester.view.physicalSize = const Size(320, 850);
      addTearDown(tester.view.reset);
      final fixture = resultFixture(
        status: 'not_yet',
        secondStatus: 'not_observed',
      );
      final first = fixture.questions[0]['payload'] as Map<String, dynamic>;
      first['instruction_vi'] = 'Hướng dẫn riêng cho vận động thô.';
      first['media'] = [
        {
          'type': 'youtube',
          'youtube_id': 'abcdefghijk',
          'alt': 'Video kỹ năng',
        },
      ];
      final second = fixture.questions[1]['payload'] as Map<String, dynamic>;
      second['question_vi'] = 'Khi ba mẹ hướng dẫn bằng lời nói kèm cử chỉ trong lúc cùng vui chơi và sắp xếp đồ vật, bé có hiểu và làm theo những việc đơn giản trong sinh hoạt hằng ngày không?';
      second['instruction_vi'] =
          'Ví dụ hướng dẫn riêng cho ngôn ngữ và giao tiếp.';
      second['media'] = [
        null,
        {'type': 'image'},
      ];
      await tester.pumpWidget(
        MaterialApp(
          builder: (context, child) => MediaQuery(
            data: MediaQuery.of(context)
                .copyWith(textScaler: const TextScaler.linear(2)),
            child: child!,
          ),
          home: AssessmentResultScreen(
            childId: 'child_an',
            attempt: fixture,
            isDemo: false,
          ),
        ),
      );
      final firstTile = find.byKey(
        const PageStorageKey('assessment-result-skill-q0'),
      );
      final secondTile = find.byKey(
        const PageStorageKey('assessment-result-skill-q1'),
      );
      final firstTitle = find.text('Câu hỏi kỹ năng số 1');
      final secondTitle = find.text(second['question_vi'] as String);
      final firstGuide = find.text(first['instruction_vi'] as String);
      final secondGuide = find.text(second['instruction_vi'] as String);
      final video = find.byType(AssessmentVideoFrame);
      double chevronTurns(Finder tile) => tester
          .widget<RotationTransition>(
            find
                .descendant(of: tile, matching: find.byType(RotationTransition))
                .first,
          )
          .turns
          .value;

      Future<void> center(Finder target) async {
        await Scrollable.ensureVisible(tester.element(target), alignment: .4);
        await tester.pumpAndSettle();
      }

      await center(firstTitle);
      expect(find.text('Kỹ năng chưa làm được (1)'), findsOneWidget);
      expect(find.text('Vận động thô'), findsOneWidget);
      expect(firstGuide, findsNothing);
      expect(video, findsNothing);
      expect(chevronTurns(firstTile), 0);
      await tester.tap(firstTitle);
      await tester.pumpAndSettle();
      expect(firstGuide, findsOneWidget);
      expect(video, findsOneWidget);
      expect(find.text('Chạm nút phát để xem ngay trong app.'), findsOneWidget);
      expect(chevronTurns(firstTile), .5);

      await center(secondTitle);
      expect(find.text('Kỹ năng cần quan sát thêm (1)'), findsOneWidget);
      expect(find.text('Ngôn ngữ và giao tiếp'), findsOneWidget);
      expect(secondGuide, findsNothing);
      await tester.tap(secondTitle);
      await tester.pumpAndSettle();
      expect(secondGuide, findsOneWidget);
      expect(firstGuide, findsOneWidget);
      expect(
        find.descendant(of: secondTile, matching: find.byType(Image)),
        findsNothing,
      );
      expect(find.byType(AssessmentResultScreen), findsOneWidget);
      expect(find.byType(AssessmentAnswersScreen), findsNothing);
      expect(find.byType(BottomSheet), findsNothing);
      expect(find.byType(Dialog), findsNothing);

      await center(firstTitle);
      await tester.tap(firstTitle);
      await tester.pumpAndSettle();
      expect(firstGuide, findsNothing);
      expect(chevronTurns(firstTile), 0);
      expect(secondGuide, findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets('historical answers display the shared uncertainty label', (
    tester,
  ) async {
    final fixture = resultFixture();
    await tester.pumpWidget(
      MaterialApp(
        home: AssessmentAnswersScreen(attempt: fixture, isDemo: false),
      ),
    );
    expect(find.text('Chưa chắc chắn'), findsOneWidget);
    expect(find.text('Chưa quan sát'), findsNothing);
    expect(fixture.answers['q0'], 'not_observed');
  });

  testWidgets(
    'result opens the existing activity, details and journal routes',
    (tester) async {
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
      final page = tester.widget<ActivitiesScreen>(
        find.byType(ActivitiesScreen),
      );
      expect(page.childId, 'child_an');
      expect(find.text('Cùng bé khám phá'), findsOneWidget);
      final play = find.text('Cùng bé chơi ngay');
      await tester.ensureVisible(play);
      await tester.tap(play);
      await tester.pumpAndSettle();
      expect(find.byType(ActivityDetailScreen), findsOneWidget);
      await tester.tap(find.text('Nhật ký'));
      await tester.pumpAndSettle();
      expect(
        tester
            .widget<ActivityJournalScreen>(find.byType(ActivityJournalScreen))
            .childId,
        'child_an',
      );
      await tester.pageBack();
      await tester.pumpAndSettle();
      await tester.pageBack();
      await tester.pumpAndSettle();
      await tester.pageBack();
      await tester.pumpAndSettle();
      expect(button.hitTestable(), findsOneWidget);
      expect(scroll.position.pixels, closeTo(offset, 1));
    },
  );
}
