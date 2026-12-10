import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:track_children/services/auth_service.dart';
import 'package:track_children/services/demo_store.dart';

const _owner = '00000000-0000-4000-8000-000000009900';
const _linkedId = '00000000-0000-4000-8000-000000009901';
const _fields = {
  'full_name': 'Bé An',
  'date_of_birth': '2025-01-01',
  'gender': 'female',
  'gestational_weeks': 35,
  'birth_weight_kg': 2.45,
};

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  late AuthService previous;
  late DemoStore store;

  setUp(() async {
    previous = AuthService.instance;
    AuthService.instance = AuthService(demoMode: true);
    SharedPreferences.setMockInitialValues({});
    DemoStore.resetInstanceForTesting();
    store = DemoStore.instance;
    await store.bindAuthenticatedUser({'id': _owner});
  });

  tearDown(() => AuthService.instance = previous);

  Map<String, dynamic> profile(Map<String, dynamic> body, String id) => {
    ...body,
    'id': id,
    'role': 'owner',
    'growthAccess': 'edit',
    'teethingAccess': 'edit',
  };

  void connect(MockClient client) {
    AuthService.instance = AuthService(client: client)..user = {'id': _owner};
    addTearDown(client.close);
  }

  test(
    'real session retries create with the same ID and updates the server',
    () async {
      final id = DemoStore.newChildId();
      var posts = 0;
      connect(
        MockClient((request) async {
          final body = jsonDecode(request.body) as Map<String, dynamic>;
          expect(body['birthWeightKg'], 2.45);
          expect(body['gestationalWeeks'], 35);
          if (request.method == 'POST') {
            expect(request.url.path, '/api/v1/children');
            expect(body['id'], id);
            if (++posts == 1) throw http.ClientException('response lost');
          } else {
            expect(request.method, 'PUT');
            expect(request.url.path, '/api/v1/children/$id');
          }
          return http.Response(
            jsonEncode(profile(body, id)),
            200,
            headers: {'content-type': 'application/json; charset=utf-8'},
          );
        }),
      );

      await expectLater(
        store.saveChild(null, _fields, creationId: id),
        throwsA(isA<AuthException>()),
      );
      expect(store.children, isEmpty);
      expect(await store.saveChild(null, _fields, creationId: id), id);
      expect(store.child?['id'], id);
      expect(store.serverChildId(id), id);
      await store.saveChild(id, {..._fields, 'full_name': 'Bé mới'});
      expect(store.children.single['full_name'], 'Bé mới');

      await store.bindAuthenticatedUser(AuthService.instance.user!);
      AuthService.instance.user = null;
      await expectLater(
        store.saveChild(null, _fields),
        throwsA(isA<AuthException>()),
      );
      expect(store.children, hasLength(1));
    },
  );

  test('legacy import reuses the mapped UUID and preserves local data after reload', () async {
    final localId = await store.saveChild(null, _fields);
    await store.saveJournalEntry(localId, {
      'id': 'local-entry',
      'title': 'Nhật ký cũ',
    });
    final prefs = await SharedPreferences.getInstance();
    final cache = jsonDecode(prefs.getString(DemoStore.storageKey)!) as Map;
    cache['serverIds'] = {localId: _linkedId};
    await prefs.setString(DemoStore.storageKey, jsonEncode(cache));
    DemoStore.resetInstanceForTesting();
    store = DemoStore.instance;
    await store.initialize();

    Map<String, dynamic>? saved;
    var imports = 0;
    connect(
      MockClient((request) async {
        if (request.method == 'GET') {
          return http.Response(
            jsonEncode({
              'children': [if (saved != null) saved],
            }),
            200,
          );
        }
        expect(request.method, 'POST');
        final body = jsonDecode(request.body) as Map<String, dynamic>;
        expect(body['id'], _linkedId);
        imports++;
        saved = profile(body, _linkedId);
        return http.Response(jsonEncode(saved), 201);
      }),
    );
    await store.reloadAuthenticatedChildren();
    await store.reloadAuthenticatedChildren();
    expect(imports, 1);
    expect(store.children.single['id'], localId);
    expect(store.serverChildId(localId), _linkedId);
    expect(await store.sharingChildId(localId), _linkedId);
    expect(store.journalEntries(localId).single['title'], 'Nhật ký cũ');
    expect(store.journalEntries(localId).single['pendingSync'], isNotNull);
  });
}
