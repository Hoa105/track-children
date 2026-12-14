import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:track_children/features/assessment/assessment_widgets.dart';
import 'package:track_children/features/home/home_profile_header.dart';
import 'package:track_children/profile_avatar.dart';
import 'package:track_children/services/auth_service.dart';
import 'package:track_children/services/demo_store.dart';

const _owner = '00000000-0000-4000-8000-000000009900';
const _child = '00000000-0000-4000-8000-000000009901';
const _old = '/children/$_child/avatar?v=11111111111111111111111111111111';
const _new = '/children/$_child/avatar?v=22222222222222222222222222222222';
const _account = '/auth/me/avatar?v=33333333333333333333333333333333';
final _image = Uint8List.fromList([1, 2, 3, 4]);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  late DemoStore store;

  setUp(() {
    SharedPreferences.setMockInitialValues({});
    DemoStore.resetInstanceForTesting();
    store = DemoStore.instance;
  });

  Future<AuthService> connect(
    Future<http.Response> Function(http.Request) handler,
  ) async {
    final previous = AuthService.instance;
    final client = MockClient(handler);
    final auth = AuthService(client: client)..user = {'id': _owner};
    AuthService.instance = auth;
    addTearDown(() {
      AuthService.instance = previous;
      client.close();
    });
    await store.bindAuthenticatedUser(auth.user!);
    return auth;
  }

  test('a failed child avatar upload keeps the old reference and draft can be retried', () async {
    var uploadAttempts = 0;
    String? avatar = _old;
    final profile = {
      'id': _child,
      'fullName': 'Be An',
      'gender': 'female',
      'dateOfBirth': '2025-04-03',
      'role': 'owner',
      'growthAccess': 'edit',
    };
    final auth = await connect((request) async {
      if (request.url.path.endsWith('/children/$_child')) {
        expect(request.method, 'PUT');
        expect(
          (jsonDecode(request.body) as Map).containsKey('avatar_base64'),
          isFalse,
        );
        return http.Response(
          jsonEncode({...profile, 'avatarUrl': avatar}),
          200,
        );
      }
      expect(request.url.path, '/api/v1/children/$_child/avatar');
      if (request.method == 'GET') return http.Response.bytes(_image, 200);
      if (request.method == 'DELETE') {
        avatar = null;
      } else {
        expect(request.method, 'PUT');
        expect(
          request.headers['content-type'],
          startsWith('multipart/form-data'),
        );
        if (++uploadAttempts == 1) return http.Response('{}', 503);
        avatar = _new;
      }
      return http.Response(jsonEncode({'avatarUrl': avatar}), 200);
    });
    await store.cacheAuthenticatedChildren(_owner, [
      {...profile, 'avatarUrl': _old},
    ]);
    final change = {'avatar_base64': base64Encode(_image)};
    await expectLater(
      store.saveChild(_child, change),
      throwsA(isA<ChildAvatarSaveException>()),
    );
    expect(store.childById(_child)?['avatar_url'], _old);
    await store.saveChild(_child, change);
    expect(store.childById(_child)?['avatar_url'], _new);
    expect(await auth.loadAvatar(_new), _image);
    await store.saveChild(_child, {'avatar_base64': null});
    expect(store.childById(_child)?['avatar_url'], isNull);
    expect(store.childById(_child)?['avatar_base64'], isNull);
  });

  test('child profile refresh applies remote avatar changes and ignores older responses', () async {
    final oldResponse = Completer<http.Response>();
    var reads = 0;
    String? avatarUrl = _new;
    http.Response children(String? url) => http.Response(
      jsonEncode({
        'children': [
          {
            'id': _child,
            'fullName': 'Bé An',
            'gender': 'female',
            'dateOfBirth': '2025-04-03',
            'role': 'member',
            'avatarUrl': url,
          },
        ],
      }),
      200,
    );
    await connect((request) async {
      expect(request.url.path, '/api/v1/children');
      return ++reads == 1 ? oldResponse.future : children(avatarUrl);
    });

    final pending = store.refreshAuthenticatedChildProfiles();
    await store.refreshAuthenticatedChildProfiles();
    expect(store.childAvatar(_child).url, _new);
    oldResponse.complete(children(_old));
    await pending;
    expect(store.childAvatar(_child).url, _new);

    avatarUrl = null;
    await store.refreshAuthenticatedChildProfiles();
    expect(store.childAvatar(_child).url, isNull);
  });

  testWidgets(
    'mounted child headers follow the saved avatar for their profile',
    (tester) async {
      await connect((request) async => http.Response('', 404));
      final profile = {
        'id': _child,
        'fullName': 'Bé An',
        'gender': 'female',
        'dateOfBirth': '2025-04-03',
        'role': 'owner',
      };
      Future<void> cache(String? url) =>
          store.cacheAuthenticatedChildren(_owner, [
            {...profile, 'avatarUrl': url},
          ]);
      await cache(_old);
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: Column(
              children: [
                HomeProfileHeader(
                  name: 'Bé An',
                  onTap: () {},
                  onSettingsTap: () {},
                  onNotificationsTap: () {},
                ),
                const AssessmentChildHeader(childId: _child),
              ],
            ),
          ),
        ),
      );

      Iterable<String?> shownUrls() => tester
          .widgetList<ProfileAvatar>(find.byType(ProfileAvatar))
          .map((widget) => widget.url);
      expect(shownUrls(), [_old, _old]);
      await cache(_new);
      await tester.pump();
      expect(shownUrls(), [_new, _new]);
      await cache(null);
      await tester.pump();
      expect(shownUrls(), [null, null]);
    },
  );

  test(
    'account avatar updates replace the legacy cache only after confirmation',
    () async {
      var attempts = 0;
      final auth = await connect((request) async {
        expect(request.url.path, '/api/v1/auth/me/avatar');
        if (request.method == 'DELETE') {
          return http.Response('{"avatarUrl":null}', 200);
        }
        expect(request.method, 'PUT');
        if (++attempts == 1) return http.Response('{}', 503);
        return http.Response(jsonEncode({'avatarUrl': _account}), 200);
      });
      await store.saveParent({'avatar_base64': base64Encode(_image)});
      await expectLater(
        auth.updateAccountAvatar(_image),
        throwsA(isA<AuthException>()),
      );
      expect(store.parent['avatar_base64'], base64Encode(_image));
      await auth.updateAccountAvatar(_image);
      expect(store.parent['avatarUrl'], _account);
      expect(store.parent['avatar_base64'], isNull);
      await auth.updateAccountAvatar(null);
      expect(store.parent['avatarUrl'], isNull);
      expect(auth.user?['avatarUrl'], isNull);
    },
  );
}
