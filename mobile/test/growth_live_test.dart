import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/io_client.dart';
import 'package:track_children/services/growth_api.dart';

class _RealHttp extends HttpOverrides {}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  test('live mobile HTTP session, child, growth update and deletion', () async {
    await HttpOverrides.runWithHttpOverrides(() async {
      final client = IOClient(HttpClient());
      final api = GrowthApi(client: client);
      await api.login('growth-live@example.com', 'Growth-live-test-123');
      try {
        final childrenRes = await api.request('GET', '/children');
        final children = childrenRes['children'] as List;
        expect(children, isNotEmpty);
        final childId = children.first['id'] as String;

        final path = '/children/$childId/growth';
        final result = await api.request('PUT', '$path/days/2026-10-15', {
          'weightKg': 8.4,
          'height': {'value': 69.5, 'measurePosition': 'lying'},
        });
        expect((result['day'] as Map)['measurements'], hasLength(2));
        final initialBmi = await api.request('GET', '$path/assessment/bmi');
        expect((initialBmi['current'] as Map)['status'], 'READY');
        expect((initialBmi['current'] as Map)['bmi'], closeTo(17.39, 0.01));

        await api.request('PUT', '$path/days/2026-10-15', {'weightKg': 9});
        final read = await api.request('GET', '$path/tracking');
        final measurements = (read['measurements'] as List)
            .cast<Map<String, dynamic>>();
        expect(measurements.length, 2);
        final weight = measurements.firstWhere((m) => m['metric'] == 'weight');
        final height = measurements.firstWhere((m) => m['metric'] == 'height');
        expect(weight['value'], 9);
        expect(height['value'], 69.5);

        final bmiReady = await api.request('GET', '$path/assessment/bmi');
        expect((bmiReady['current'] as Map)['status'], 'READY');

        await api.request('DELETE', '$path/measurements/${weight['id']}');
        final after = await api.request('GET', '$path/assessment/bmi');
        expect(after['current'], isNull);

        await api.request('DELETE', '$path/measurements/${height['id']}');
        final emptyRead = await api.request('GET', '$path/tracking');
        expect(emptyRead['measurements'], isEmpty);
      } finally {
        await api.logout();
        client.close();
      }
    }, _RealHttp());
  }, skip: !const bool.fromEnvironment('GROWTH_LIVE_TEST'), timeout: const Timeout(Duration(seconds: 90)));
}
