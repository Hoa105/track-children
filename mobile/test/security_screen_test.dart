import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:track_children/features/settings/security_screen.dart';
import 'package:track_children/services/auth_service.dart';

http.Response jsonResponse(Map<String, dynamic> value) => http.Response(
  jsonEncode(value),
  200,
  headers: {'content-type': 'application/json; charset=utf-8'},
);
Map<String, dynamic> session() => {
  'accessToken': 'new-access',
  'refreshToken': 'new-refresh',
  'user': {'id': 'user'},
};
Map<String, dynamic> ticket() => {
  'transactionId': 'ticket',
  'transactionToken': 'secret',
  'targetMasked': 'n***@example.com',
  'expiresAt': DateTime.now().add(const Duration(minutes: 5)).toIso8601String(),
  'resendAvailableAt': DateTime.now()
      .add(const Duration(seconds: 60))
      .toIso8601String(),
};
Future<void> tap(WidgetTester tester, String text) async {
  final finder = find.text(text).last;
  await tester.ensureVisible(finder);
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

void main() {
  setUp(() => FlutterSecureStorage.setMockInitialValues({}));
  testWidgets('legacy backend shows account details and supported actions', (
    tester,
  ) async {
    final calls = <String>[];
    AuthService.instance = AuthService(
      client: MockClient((request) async {
        final path = request.url.path;
        calls.add(path);
        if (path.endsWith('/security')) {
          return http.Response('{"detail":"Not Found"}', 404);
        }
        expect(path, '/api/v1/auth/me');
        return jsonResponse({'email': 'parent@example.com'});
      }),
    );

    await tester.pumpWidget(const MaterialApp(home: SecurityScreen()));
    await tester.pumpAndSettle();

    expect(find.textContaining('parent@example.com'), findsOneWidget);
    expect(find.text('Đổi mật khẩu'), findsOneWidget);
    expect(find.textContaining('HTTP_404'), findsNothing);
    expect(find.text('LIÊN KẾT TÀI KHOẢN'), findsNothing);
    await tap(tester, 'Email');
    expect(find.byType(AlertDialog), findsNothing);
    expect(calls, ['/api/v1/auth/v2/security', '/api/v1/auth/me']);
  });

  test(
    'legacy password change replaces the revoked session by signing in',
    () async {
      final calls = <String>[];
      var logins = 0;
      final profile = {'id': 'user', 'email': 'parent@example.com'};
      final service = AuthService(
        client: MockClient((request) async {
          final path = request.url.path;
          calls.add(path);
          switch (path) {
            case '/api/v1/auth/login':
              final body = jsonDecode(request.body) as Map;
              expect(body['email'], profile['email']);
              expect(body['password'], logins == 0 ? 'Current!9' : 'Updated!9');
              expect(body['rememberMe'], false);
              logins++;
              return jsonResponse({
                'accessToken': 'access-$logins',
                'refreshToken': 'refresh-$logins',
                'user': profile,
              });
            case '/api/v1/auth/v2/password/change':
              return http.Response('{"detail":"Not Found"}', 404);
            case '/api/v1/auth/me':
              return jsonResponse(profile);
            case '/api/v1/auth/change-password':
              expect(request.headers['authorization'], 'Bearer access-1');
              expect(jsonDecode(request.body), {
                'currentPassword': 'Current!9',
                'newPassword': 'Updated!9',
              });
              return http.Response('', 204);
            default:
              fail('Unexpected request $path');
          }
        }),
      );
      await service.login('parent@example.com', 'Current!9', remember: false);
      await service.changePassword(
        currentPassword: 'Current!9',
        newPassword: 'Updated!9',
      );

      expect(service.signedIn, true);
      expect(await service.accessToken(), 'access-2');
      expect(calls, [
        '/api/v1/auth/login',
        '/api/v1/auth/v2/password/change',
        '/api/v1/auth/me',
        '/api/v1/auth/change-password',
        '/api/v1/auth/login',
      ]);
    },
  );

  testWidgets('email change requires current proof then new-channel OTP', (
    tester,
  ) async {
    final calls = <String>[];
    AuthService.instance = AuthService(
      client: MockClient((request) async {
        final path = request.url.path;
        calls.add(path);
        if (path.endsWith('/security')) {
          return jsonResponse({
            'hasPassword': true,
            'providers': [],
            'ownedChildren': 0,
          });
        }
        if (path.endsWith('/reauth')) {
          final body = jsonDecode(request.body);
          expect(body['action'], 'change_email');
          expect(body['target'], 'new@example.com');
          expect(body['currentPassword'], 'Current!9');
          return jsonResponse(ticket());
        }
        if (path.endsWith('/email/start')) return jsonResponse(ticket());
        if (path.endsWith('/email/verify')) {
          expect(jsonDecode(request.body)['code'], '012345');
          return jsonResponse(session());
        }
        fail('Unexpected request $path');
      }),
    );
    await tester.pumpWidget(const MaterialApp(home: SecurityScreen()));
    await tester.pumpAndSettle();
    await tap(tester, 'Email');
    await tester.enterText(find.byType(TextFormField), 'new@example.com');
    await tap(tester, 'Tiếp tục');
    await tester.pump(const Duration(seconds: 1));
    await tester.pumpAndSettle();
    await tap(tester, 'Mật khẩu hiện tại');
    await tester.enterText(find.byType(TextFormField), 'Current!9');
    await tap(tester, 'Tiếp tục');
    await tester.pump(const Duration(seconds: 1));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('security-otp')), findsOneWidget);
    expect(calls.where((p) => p.endsWith('/email/verify')), isEmpty);
    await tester.enterText(
      find.byKey(const ValueKey('security-otp')),
      '012345',
    );
    await tester.pump();
    await tap(tester, 'Xác minh');
    expect(calls.where((p) => p.endsWith('/email/verify')).length, 1);
    expect(AuthService.instance.signedIn, true);
    await tester.pumpWidget(const SizedBox());
  });
  test(
    'setup password accepts replacement credentials and preserves confirmation',
    () async {
      final service = AuthService(
        client: MockClient((request) async {
          expect(request.url.path, '/api/v1/auth/v2/password/setup');
          final body = jsonDecode(request.body);
          expect(body['newPassword'], 'Q7!m2#Zx');
          expect(body['confirmPassword'], 'Q7!m2#Zx');
          return jsonResponse(session());
        }),
      );
      await service.setupPassword(ticket(), 'Q7!m2#Zx', 'Q7!m2#Zx');
      expect(service.signedIn, true);
    },
  );
}
