import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:image_picker/image_picker.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:track_children/services/demo_store.dart';
import 'package:track_children/features/account/account_settings_screen.dart';
import 'package:track_children/features/settings/live_change_password_dialog.dart';
import 'package:track_children/features/settings/settings_screen.dart';
import 'package:track_children/profile_avatar.dart';
import 'package:track_children/services/auth_service.dart';

const _avatarUrl = '/auth/me/avatar?v=22222222222222222222222222222222';
const _oldAvatarUrl = '/auth/me/avatar?v=11111111111111111111111111111111';
const _photo =
    'iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAEklEQVR4nGNMWF7HwMDAxAAGABJIAYk3Ui5EAAAAAElFTkSuQmCC';
const _profile = {
  'id': 'server-user',
  'displayName': 'Parent',
  'email': 'parent@example.com',
  'defaultRelationship': 'mother',
};

class _AvatarPicker extends ImagePicker {
  @override
  Future<XFile?> pickImage({
    required ImageSource source,
    double? maxWidth,
    double? maxHeight,
    int? imageQuality,
    CameraDevice preferredCameraDevice = CameraDevice.rear,
    bool requestFullMetadata = true,
  }) async {
    expect(source, ImageSource.gallery);
    expect(requestFullMetadata, isFalse);
    return XFile.fromData(base64Decode(_photo), mimeType: 'image/png');
  }
}

void main() {
  late AuthService original;
  setUp(() {
    original = AuthService.instance;
    AuthService.instance = AuthService();
    FlutterSecureStorage.setMockInitialValues({});
    SharedPreferences.setMockInitialValues({});
    DemoStore.resetInstanceForTesting();
  });
  tearDown(() => AuthService.instance = original);

  testWidgets(
    'avatar-only edit preserves the draft on failure and saves or removes on confirm',
    (tester) async {
      String? avatar = _oldAvatarUrl;
      var uploads = 0;
      var profileWrites = 0;
      AuthService.instance = AuthService(
        client: MockClient((request) async {
          if (request.url.path.endsWith('/auth/me')) {
            if (request.method == 'PATCH') profileWrites++;
            return http.Response(
              jsonEncode({..._profile, 'avatarUrl': avatar}),
              200,
            );
          }
          expect(request.url.path, '/api/v1/auth/me/avatar');
          if (request.method == 'GET') {
            return http.Response.bytes(base64Decode(_photo), 200);
          }
          if (request.method == 'PUT') {
            expect(
              request.headers['content-type'],
              startsWith('multipart/form-data'),
            );
            if (++uploads == 1) return http.Response('{}', 503);
            avatar = _avatarUrl;
          } else {
            expect(request.method, 'DELETE');
            avatar = null;
          }
          return http.Response(jsonEncode({'avatarUrl': avatar}), 200);
        }),
      )..user = {..._profile, 'avatarUrl': avatar};
      final store = DemoStore.instance;
      await store.bindAuthenticatedUser(AuthService.instance.user!);
      await tester.pumpWidget(
        MaterialApp(home: AccountSettingsScreen(imagePicker: _AvatarPicker())),
      );
      await tester.pumpAndSettle();

      Future<void> openPicker() async {
        await tester.tap(find.byKey(const ValueKey('edit-account-avatar')));
        await tester.pumpAndSettle();
      }

      await openPicker();
      await tester.tap(find.text('Chọn từ thư viện ảnh'));
      await tester.pumpAndSettle();
      expect(store.accountAvatar.url, _oldAvatarUrl);
      await tester.tap(find.byTooltip('Lưu thay đổi'));
      await tester.pumpAndSettle();
      expect(
        find.text('Chưa cập nhật được ảnh đại diện. Vui lòng thử lại.'),
        findsOneWidget,
      );
      expect(
        tester.widget<ProfileAvatar>(find.byType(ProfileAvatar)).preview,
        base64Decode(_photo),
      );
      expect(store.accountAvatar.url, _oldAvatarUrl);
      await tester.tap(find.byTooltip('Lưu thay đổi'));
      await tester.pumpAndSettle();
      expect(store.accountAvatar.url, _avatarUrl);

      await tester.pump(const Duration(seconds: 5));
      await tester.pumpAndSettle();
      await openPicker();
      await tester.tap(find.text('Gỡ ảnh hiện tại'));
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.text('Hủy'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Hủy'));
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.byKey(const ValueKey('edit-account-avatar')));
      await tester.pumpAndSettle();
      expect(store.accountAvatar.url, _avatarUrl);

      await openPicker();
      await tester.tap(find.text('Gỡ ảnh hiện tại'));
      await tester.pumpAndSettle();
      await tester.tap(find.byTooltip('Lưu thay đổi'));
      await tester.pumpAndSettle();
      expect(store.accountAvatar.url, isNull);
      expect(profileWrites, 0);
    },
  );

  testWidgets(
    'personal card and navigation show the latest saved account avatar',
    (tester) async {
      String? avatar = _oldAvatarUrl;
      final auth = AuthService(
        client: MockClient((request) async {
          if (request.url.path.endsWith('/avatar')) {
            return http.Response('', 404);
          }
          return http.Response(
            jsonEncode({..._profile, 'avatarUrl': avatar}),
            200,
          );
        }),
      )..user = {..._profile, 'avatarUrl': avatar};
      AuthService.instance = auth;
      await DemoStore.instance.bindAuthenticatedUser(auth.user!);
      await tester.pumpWidget(const MaterialApp(home: SettingsScreen()));
      await tester.pumpAndSettle();
      Iterable<String?> urls() => tester
          .widgetList<ProfileAvatar>(find.byType(ProfileAvatar))
          .map((widget) => widget.url);
      expect(urls(), [_oldAvatarUrl, _oldAvatarUrl]);
      avatar = _avatarUrl;
      await auth.currentUser();
      await tester.pumpAndSettle();
      expect(urls(), [_avatarUrl, _avatarUrl]);
      avatar = null;
      await auth.currentUser();
      await tester.pumpAndSettle();
      expect(urls(), [null, null]);
    },
  );

  for (final editing in [false, true]) {
    testWidgets(
      'cache renders immediately; background response respects editing=$editing',
      (tester) async {
        final response = Completer<http.Response>();
        AuthService.instance = AuthService(
          client: MockClient((_) => response.future),
        )..user = {'id': 'server-user'};
        await DemoStore.instance.bindAuthenticatedUser({
          'id': 'server-user',
          'displayName': 'Cached',
          'defaultRelationship': 'mother',
        });
        await tester.pumpWidget(
          const MaterialApp(home: AccountSettingsScreen(fullName: 'Cached')),
        );
        expect(find.text('Cached'), findsWidgets);
        if (editing) {
          await tester.tap(find.byIcon(Icons.edit_outlined));
          await tester.pump();
          await tester.enterText(find.byType(TextFormField).first, 'My draft');
        }
        response.complete(
          http.Response(
            jsonEncode({
              'id': 'server-user',
              'displayName': 'Fresh',
              'email': 'fresh@example.com',
              'phone': null,
              'defaultRelationship': 'other_guardian',
            }),
            200,
          ),
        );
        await tester.pumpAndSettle();
        final fields = tester
            .widgetList<TextField>(find.byType(TextField))
            .toList();
        expect(fields.first.controller!.text, editing ? 'My draft' : 'Fresh');
        expect(DemoStore.instance.parent['fullName'], 'Fresh');
        expect(AuthService.instance.user!['displayName'], 'Fresh');
        if (!editing) {
          expect(fields[1].controller!.text, 'fresh@example.com');
          expect(fields[2].controller!.text, '');
        }
      },
    );
  }

  testWidgets('offline refresh keeps cached profile visible', (tester) async {
    AuthService.instance = AuthService(
      client: MockClient((_) async {
        throw http.ClientException('offline');
      }),
    )..user = {'id': 'server-user'};
    await tester.pumpWidget(
      const MaterialApp(home: AccountSettingsScreen(fullName: 'Cached')),
    );
    await tester.pumpAndSettle();
    expect(find.text('Cached'), findsWidgets);
    expect(AuthService.instance.signedIn, true);
    expect(tester.takeException(), isNull);
  });

  testWidgets('revoked session requests login again', (tester) async {
    var requestedLogin = false;
    AuthService.instance = AuthService(
      client: MockClient(
        (_) async => http.Response(
          jsonEncode({
            'error': {'code': 'SESSION_REVOKED'},
          }),
          401,
        ),
      ),
    )..user = {'id': 'server-user'};
    await tester.pumpWidget(
      MaterialApp(
        home: AccountSettingsScreen(
          fullName: 'Cached',
          onSessionExpired: () => requestedLogin = true,
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(AuthService.instance.signedIn, false);
    expect(requestedLogin, true);
  });

  testWidgets('editing keeps email and phone read-only', (tester) async {
    await tester.pumpWidget(const MaterialApp(home: AccountSettingsScreen()));
    await tester.tap(find.byIcon(Icons.edit_outlined));
    await tester.pump();
    final fields = tester
        .widgetList<TextField>(find.byType(TextField))
        .toList();
    expect(fields[0].readOnly, false);
    expect(fields[1].readOnly, true);
    expect(fields[2].readOnly, true);
  });

  testWidgets('wrong password keeps dialog open for correction', (
    tester,
  ) async {
    final original = AuthService.instance;
    addTearDown(() => AuthService.instance = original);
    AuthService.instance = AuthService(
      client: MockClient((request) async {
        return http.Response(
          jsonEncode({
            'error': {'code': 'INVALID_CREDENTIALS'},
          }),
          401,
        );
      }),
    );
    await tester.pumpWidget(
      MaterialApp(
        home: Builder(
          builder: (context) {
            return Scaffold(
              body: TextButton(
                onPressed: () => showDialog<bool>(
                  context: context,
                  builder: (_) => const LiveChangePasswordDialog(),
                ),
                child: const Text('Open'),
              ),
            );
          },
        ),
      ),
    );
    await tester.tap(find.text('Open'));
    await tester.pumpAndSettle();
    final fields = find.byType(TextFormField);
    await tester.enterText(fields.at(0), 'wrong-password');
    await tester.enterText(fields.at(1), 'new-password');
    await tester.enterText(fields.at(2), 'new-password');
    await tester.tap(find.text('Xác nhận'));
    await tester.pumpAndSettle();
    expect(find.byType(LiveChangePasswordDialog), findsOneWidget);
    expect(find.text('Mật khẩu hiện tại chưa đúng.'), findsOneWidget);
  });
}
