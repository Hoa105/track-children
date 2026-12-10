import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:track_children/features/notifications/growth_reminder_settings_screen.dart';
import 'package:track_children/features/notifications/notification_settings_screen.dart';
import 'package:track_children/services/auth_service.dart';

const _growthPath = '/api/v1/notifications/growth/child-1';
const _preferencesPath = '/api/v1/notifications/preferences';

http.Response _json(Object body, [int status = 200]) =>
    http.Response(jsonEncode(body), status);

void _connect(Future<http.Response> Function(http.Request) handler) {
  final previousAuth = AuthService.instance;
  final client = MockClient(handler);
  AuthService.instance = AuthService(client: client)..user = {'id': 'owner'};
  addTearDown(() {
    AuthService.instance = previousAuth;
    client.close();
  });
}

http.Response _inbox() =>
    _json({'items': [], 'has_more': false, 'unread_count': 0});

void main() {
  testWidgets(
    'preferences report errors and retry with the same time and toggle',
    (tester) async {
      var loads = 0;
      final requests = <Map<String, dynamic>>[];
      _connect((request) async {
        switch (request.url.path) {
          case _preferencesPath when request.method == 'GET':
            return ++loads == 1
                ? _json({}, 503)
                : _json({
                    'push_enabled': true,
                    'send_hour': 8,
                    'send_minute': 5,
                  });
          case _preferencesPath:
            requests.add(jsonDecode(request.body) as Map<String, dynamic>);
            return requests.length == 1 ? _json({}, 503) : _json(requests.last);
          case '/api/v1/children':
            return _json({'children': []});
          case '/api/v1/notifications':
            return _inbox();
        }
        throw StateError(
          'Unexpected request: ${request.method} ${request.url}',
        );
      });
      await tester.pumpWidget(
        const MaterialApp(home: NotificationSettingsScreen()),
      );
      await tester.pumpAndSettle();
      expect(find.text('Chưa tải được cài đặt thông báo.'), findsOneWidget);
      expect(find.text('Lưu cài đặt'), findsNothing);
      await tester.tap(find.text('Thử lại'));
      await tester.pumpAndSettle();

      tester
          .widget<NotificationTimeWheelPicker>(
            find.byType(NotificationTimeWheelPicker),
          )
          .onChanged(10, 35);
      await tester.pumpAndSettle();
      await tester.tap(find.text('Thông báo trên thiết bị'));
      await tester.pumpAndSettle();

      await tester.tap(find.text('Lưu cài đặt'));
      await tester.pumpAndSettle();
      expect(
        find.text('Chưa lưu được cài đặt thông báo. Vui lòng thử lại.'),
        findsOneWidget,
      );
      expect(find.text('Đã lưu cài đặt thông báo.'), findsNothing);
      await tester.tap(find.text('Lưu cài đặt'));
      await tester.pumpAndSettle();
      expect(find.text('Đã lưu cài đặt thông báo.'), findsOneWidget);
      expect(requests, hasLength(2));
      expect(requests.first, requests.last);
      expect(requests.last['push_enabled'], isFalse);
      expect(requests.last['send_hour'], 10);
      expect(requests.last['send_minute'], 35);
    },
  );

  testWidgets(
    'growth settings retry one request with all three draft metrics',
    (tester) async {
      final requests = <Map<String, dynamic>>[];
      _connect((request) async {
        if (request.url.path == '/api/v1/notifications') return _inbox();
        expect(request.url.path, _growthPath);
        if (request.method == 'GET') {
          return _json({
            'metrics': {
              for (final metric in ['weight', 'height', 'head_circumference'])
                metric: {
                  'enabled': true,
                  'mode': 'age_based',
                  'age_based_interval': 30,
                },
            },
          });
        }
        expect(request.method, 'PUT');
        requests.add(jsonDecode(request.body) as Map<String, dynamic>);
        return requests.length == 1 ? _json({}, 503) : _json({'ok': true});
      });
      await tester.pumpWidget(
        const MaterialApp(
          home: GrowthReminderSettingsScreen(
            childId: 'child-1',
            childName: 'Bé An',
          ),
        ),
      );
      await tester.pumpAndSettle();
      final toggle = find.byType(Switch).first;
      await tester.tap(toggle);
      await tester.pumpAndSettle();
      await tester.tap(find.text('Lưu cài đặt'));
      await tester.pumpAndSettle();
      expect(
        find.text('Chưa lưu được cài đặt nhắc số đo. Vui lòng thử lại.'),
        findsOneWidget,
      );
      expect(find.text('Đã lưu cài đặt nhắc số đo.'), findsNothing);
      expect(tester.widget<Switch>(toggle).value, isFalse);

      await tester.tap(find.text('Lưu cài đặt'));
      await tester.pumpAndSettle();
      expect(find.text('Đã lưu cài đặt nhắc số đo.'), findsOneWidget);
      expect(requests, hasLength(2));
      expect(requests.first, requests.last);
      expect(
        requests.last.keys,
        unorderedEquals(['weight', 'height', 'head_circumference']),
      );
      expect(requests.last['weight']['enabled'], isFalse);
    },
  );
}
