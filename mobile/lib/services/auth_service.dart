import 'dart:async';
import 'dart:convert';
import 'dart:math';

import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:http/http.dart' as http;

import 'api_config.dart';
import 'demo_store.dart';
import 'social_identity.dart';

class AuthException implements Exception {
  AuthException(this.code, this.details);
  final String code;
  final Map<String, dynamic> details;
  @override
  String toString() => switch (code) {
    'VALIDATION_ERROR' =>
      'Thông tin chưa hợp lệ. Vui lòng kiểm tra: ${((details['fields'] as Map?)?.keys ?? ['thông tin đã nhập']).map((field) => switch (field.toString().split('.').first) {
        'currentPassword' => 'mật khẩu hiện tại',
        'confirmPassword' => 'xác nhận mật khẩu',
        'target' || 'identifier' => 'email hoặc số điện thoại',
        'providerCredential' || 'credential' => 'xác minh Google/Apple',
        'newPassword' => 'mật khẩu mới (8–64 ký tự)',
        'defaultRelationship' => 'vai trò với bé',
        'password' => 'mật khẩu (8–64 ký tự)',
        'email' => 'email',
        'phone' => 'số điện thoại',
        'username' => 'tên người dùng',
        'fullName' || 'displayName' => 'tên hiển thị',
        'acceptedTerms' => 'điều khoản',
        'consents' => 'điều khoản',
        'code' => 'mã OTP',
        _ => field.toString(),
      }).join(', ')}.',
    'SESSION_EXPIRED' ||
    'SESSION_REVOKED' => 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.',
    'INVALID_CREDENTIALS' => 'Email, số điện thoại hoặc mật khẩu chưa đúng.',
    'ACCOUNT_CONFLICT' => 'Email hoặc số điện thoại đã được dùng.',
    'OTP_DELIVERY_UNAVAILABLE' =>
      'Kênh gửi mã xác minh chưa sẵn sàng. Vui lòng thử lại sau.',
    'OTP_FIRST_UNAVAILABLE' => 'Đăng ký bằng số điện thoại đang được cập nhật. Bạn có thể tiếp tục với Google hoặc Apple.',
    'AUTH_V2_UNAVAILABLE' || 'AUTH_CLIENT_UPGRADE_REQUIRED' =>
      'Dịch vụ xác thực đang được cập nhật. Vui lòng thử lại sau.',
    'TRANSACTION_INVALID' =>
      'Phiên xác minh đã hết hạn hoặc không còn hợp lệ. Vui lòng bắt đầu lại.',
    'LEGAL_DOCUMENTS_CHANGED' =>
      'Điều khoản đã được cập nhật. Vui lòng bắt đầu lại và đọc nội dung mới.',
    'PASSWORD_POLICY_UNAVAILABLE' =>
      'Dịch vụ bảo mật chưa sẵn sàng. Vui lòng thử lại sau.',
    'CURRENT_PASSWORD_INVALID' => 'Mật khẩu hiện tại không chính xác.',
    'PASSWORD_CHANGED_LOGIN_REQUIRED' =>
      'Đã đổi mật khẩu. Vui lòng đăng nhập lại bằng mật khẩu mới.',
    'ACCOUNT_ALREADY_CREATED' => 'Tài khoản đã được tạo. Vui lòng đăng nhập.',
    'VERIFIED_IDENTIFIER_REQUIRED' =>
      'Hãy xác minh email hoặc số điện thoại trước khi tiếp tục.',
    'CHILD_OWNERSHIP_REQUIRED' => 'Hãy chuyển quyền hoặc xóa các hồ sơ trẻ đang sở hữu trước khi xóa tài khoản.',
    'LAST_LOGIN_METHOD' =>
      'Hãy thiết lập thêm phương thức đăng nhập trước khi hủy liên kết.',
    'PROVIDER_ALREADY_LINKED' => 'Phương thức này đã được liên kết.',
    'PROVIDER_NOT_LINKED' => 'Phương thức này chưa được liên kết.',
    'SOCIAL_REAUTH_REQUIRED' =>
      'Vui lòng xác thực lại với Google hoặc Apple để tiếp tục.',
    'PASSWORD_UNCHANGED' => 'Mật khẩu mới phải khác mật khẩu hiện tại.',
    'RECOVERY_SUPPORT_REQUIRED' ||
    'RECOVERY_ADDITIONAL_VERIFICATION_REQUIRED' => 'Yêu cầu này cần được kiểm tra thêm để bảo vệ tài khoản. Vui lòng dùng phương thức đã liên kết hoặc liên hệ hỗ trợ.',
    'LEGAL_DOCUMENTS_UNAVAILABLE' =>
      'Chưa tải được điều khoản. Vui lòng thử lại sau.',
    'LEGAL_CONSENT_REQUIRED' => 'Vui lòng đồng ý với điều khoản và chính sách.',
    'OTP_INVALID' => 'Mã OTP chưa đúng.',
    'OTP_EXPIRED' => 'Mã OTP đã hết hạn. Vui lòng gửi lại.',
    'RATE_LIMITED' || 'LOGIN_TEMPORARILY_LOCKED' =>
      'Bạn đã thử quá nhiều lần. Vui lòng chờ rồi thử lại.',
    'OTP_ATTEMPTS_EXCEEDED' => 'Đã hết lượt nhập mã. Vui lòng gửi lại OTP.',
    'REGISTRATION_CHALLENGE_INVALID' =>
      'Phiên xác thực đã hết hạn. Vui lòng đăng nhập lại.',
    'ACCOUNT_LOCKED' => 'Tài khoản đã bị khóa.',
    'SOCIAL_AUTH_NOT_CONFIGURED' => 'Đăng nhập Google/Apple chưa được cấu hình. Vui lòng liên hệ nhóm phát triển.',
    'GOOGLE_CLIENT_ID_MISSING' =>
      'App chưa có Google client ID. Vui lòng cấu hình và chạy lại app.',
    'GOOGLE_OAUTH_CONFIGURATION_ERROR' => 'Cấu hình Google OAuth chưa khớp. Cần kiểm tra Web client ID, package Android và SHA-1 của khóa ký app.',
    'SOCIAL_PLATFORM_UNSUPPORTED' =>
      'Phương thức này chưa được hỗ trợ trên nền tảng đang dùng.',
    'SOCIAL_CANCELLED' => 'Chưa đăng nhập được. Kiểm tra mạng và thử lại.',
    'SOCIAL_SIGN_IN_FAILED' || 'SOCIAL_TOKEN_INVALID' =>
      'Không xác minh được Google/Apple. Vui lòng thử lại.',
    'SOCIAL_PROVIDER_UNAVAILABLE' =>
      'Chưa kết nối được Google/Apple. Vui lòng thử lại sau.',
    'SOCIAL_EMAIL_NOT_VERIFIED' =>
      'Nhà cung cấp chưa xác nhận email của tài khoản này.',
    'SOCIAL_ACCOUNT_CONFLICT' =>
      'Email đã có tài khoản. Vui lòng đăng nhập bằng phương thức đã đăng ký.',
    'NETWORK_ERROR' =>
      'Không thể kết nối máy chủ ứng dụng. Vui lòng thử lại sau.',
    'SERVER_RESPONSE_INVALID' => 'Máy chủ phản hồi lỗi. Vui lòng thử lại.',
    'RATE_LIMIT_UNAVAILABLE' ||
    'DATABASE_UNAVAILABLE' => 'Máy chủ tạm thời bận. Vui lòng thử lại.',
    _ when code.startsWith('HTTP_5') =>
      'Máy chủ tạm thời lỗi. Vui lòng thử lại.',
    _ => 'Chưa thực hiện được yêu cầu ($code).',
  };
}

class SocialRegistrationConsent {
  const SocialRegistrationConsent({
    required this.relationship,
    this.displayName,
  });

  final String relationship;
  final String? displayName;
}

class AuthService {
  AuthService({
    http.Client? client,
    FlutterSecureStorage? storage,
    Future<Map<String, dynamic>> Function(String, String?)?
    socialIdentityProvider,
    this.demoMode = false,
  }) : _client = client ?? http.Client(),
       _storage = storage ?? const FlutterSecureStorage(),
       _socialIdentityProvider =
           socialIdentityProvider ??
           ((provider, nonce) =>
               SocialIdentity.authenticate(provider, nonce: nonce));
  static const demoEnabled = bool.fromEnvironment(
    'DEMO_MODE',
    defaultValue: false,
  );
  static AuthService instance = AuthService(demoMode: demoEnabled);
  final bool demoMode;
  Map<String, dynamic>? _pendingRegistration;
  static final baseUrl = apiBaseUrl;
  final http.Client _client;
  final FlutterSecureStorage _storage;
  final Future<Map<String, dynamic>> Function(String, String?)
  _socialIdentityProvider;
  String? _access;
  String? _refresh;
  bool _remember = true;
  Future<void>? _refreshing;
  int _generation = 0;
  int _profileRevision = 0;
  int _profileRead = 0;
  int _appliedProfileRead = 0;
  Future<void>? _accountAvatarWrite;
  Map<String, dynamic>? user;
  bool get signedIn => user != null;

  /// Shared authenticated transport for child features; no second token store.
  Future<Map<String, dynamic>> authorizedRequest(
    String method,
    String path, {
    Map<String, dynamic>? body,
  }) => _request(
    path,
    body: body,
    authorized: true,
    method: method,
    timeout: const Duration(seconds: 30),
  );

  Future<Map<String, dynamic>> _request(
    String path, {
    Map<String, dynamic>? body,
    bool authorized = false,
    bool retry = true,
    String? method,
    Duration timeout = const Duration(seconds: 20),
  }) async {
    final generation = _generation;
    try {
      final headers = <String, String>{
        'Content-Type': 'application/json',
        if (authorized && _access != null) 'Authorization': 'Bearer $_access',
      };
      final uri = Uri.parse('$baseUrl$path');
      final request = http.Request(
        method ?? (body == null ? 'GET' : 'POST'),
        uri,
      )..headers.addAll(headers);
      if (body != null) request.body = jsonEncode(body);
      final response = await http.Response.fromStream(
        await _client.send(request).timeout(timeout),
      ).timeout(timeout);
      if (generation != _generation) throw AuthException('SESSION_CHANGED', {});
      var result = <String, dynamic>{};
      if (response.body.isNotEmpty) {
        try {
          final decoded = jsonDecode(response.body);
          if (decoded is! Map<String, dynamic>) throw const FormatException();
          result = decoded;
        } on FormatException {
          throw AuthException(
            response.statusCode >= 400
                ? 'HTTP_${response.statusCode}'
                : 'SERVER_RESPONSE_INVALID',
            {},
          );
        }
      }
      if (response.statusCode >= 400) {
        final rawError = result['error'];
        final error = rawError is Map<String, dynamic>
            ? rawError
            : <String, dynamic>{};
        if (authorized && retry && error['code'] == 'ACCESS_TOKEN_EXPIRED') {
          await refresh();
          if (generation != _generation) {
            throw AuthException('SESSION_CHANGED', {});
          }
          return await _request(
            path,
            body: body,
            authorized: true,
            retry: false,
            method: method,
            timeout: timeout,
          );
        }
        throw AuthException(
          error['code'] is String
              ? error['code'] as String
              : 'HTTP_${response.statusCode}',
          {
            if (int.tryParse(response.headers['retry-after'] ?? '')
                case final int seconds)
              'retryAfter': seconds,
            if (error['details'] is Map)
              ...Map<String, dynamic>.from(error['details'] as Map),
            if (error['fields'] is Map) 'fields': error['fields'],
            // HTTPException của FastAPI: {"detail": "câu thông báo tiếng Việt"}
            if (result['detail'] is String) 'message': result['detail'],
          },
        );
      }
      return result;
    } on AuthException {
      rethrow;
    } on TimeoutException {
      throw AuthException('NETWORK_ERROR', {});
    } on http.ClientException {
      throw AuthException('NETWORK_ERROR', {});
    }
  }

  Future<Map<String, dynamic>> device() async {
    var id = await _storage.read(key: 'auth.device');
    if (id == null) {
      final rng = Random.secure();
      id = List.generate(
        24,
        (_) => rng.nextInt(256).toRadixString(16).padLeft(2, '0'),
      ).join();
      await _storage.write(key: 'auth.device', value: id);
    }
    return {
      'deviceId': id,
      'platform': kIsWeb
          ? 'web'
          : defaultTargetPlatform == TargetPlatform.iOS
          ? 'ios'
          : 'android',
    };
  }

  Future<List<Map<String, dynamic>>> documents() async {
    if (demoMode) {
      return [
        {
          'id': 'demo-terms',
          'docType': 'Điều khoản mẫu',
          'version': 'demo',
          'content': 'Chế độ dữ liệu mẫu, thông tin chỉ lưu trên thiết bị.',
          'isRequired': true,
        },
      ];
    }
    final data = await _request('/legal-documents?context=registration');
    return (data['documents'] as List).cast<Map<String, dynamic>>();
  }

  Map<String, dynamic> _demoChallenge() => {
    'verificationId': 'demo-registration',
    'registrationToken': 'demo',
    'targetMasked': 'thiết bị này (OTP mẫu: 123456)',
    'expiresAt': DateTime.now()
        .add(const Duration(minutes: 5))
        .toIso8601String(),
    'resendAvailableAt': DateTime.now().toIso8601String(),
  };

  Future<Map<String, dynamic>> register(Map<String, dynamic> data) async {
    if (demoMode) {
      _pendingRegistration = Map<String, dynamic>.from(data);
      return _demoChallenge();
    }
    final result = await _request('/auth/register', body: data);
    return result;
  }

  Future<bool> socialRegister(
    String provider, {
    required bool acceptedTerms,
    String relationship = 'mother',
    String? displayName,
    bool remember = true,
    Future<SocialRegistrationConsent?> Function(Map<String, dynamic> account)?
    requestConsent,
  }) async {
    if (!acceptedTerms && requestConsent == null) {
      throw AuthException('LEGAL_CONSENT_REQUIRED', {});
    }
    Map<String, dynamic>? challenge;
    if (provider == 'apple') {
      challenge = await _request('/auth/social/apple/challenge', body: {});
    }
    try {
      final credential = await _socialIdentityProvider(
        provider,
        challenge?['nonce'] as String?,
      );
      final started = await _request(
        '/auth/v2/social/start',
        body: {
          'provider': provider,
          'idToken': credential['idToken'],
          if (credential['authorizationCode'] != null)
            'authorizationCode': credential['authorizationCode'],
          if (challenge != null) 'challenge': challenge['challenge'],
          'displayName': credential['displayName'] ?? '',
          'device': await device(),
          'rememberMe': remember,
        },
      );
      if (started['requiresProfile'] != true) {
        await _accept(started, remember);
        return false;
      }
      if (requestConsent != null) {
        final consent = await requestConsent({
          'displayName': started['displayName'],
          'email': credential['email'],
        });
        if (consent == null) throw AuthException('SOCIAL_CANCELLED', {});
        relationship = consent.relationship;
        displayName = consent.displayName ?? displayName;
      }
      final result = await _request(
        '/auth/v2/social/complete',
        body: {
          'transactionId': started['transactionId'],
          'transactionToken': started['transactionToken'],
          'documentsDigest': started['documentsDigest'],
          'displayName': (displayName ?? started['displayName'] ?? '')
              .toString()
              .trim(),
          'defaultRelationship': relationship,
          'acceptedTerms': true,
          'device': await device(),
          'rememberMe': remember,
        },
      );
      if (result['requiresLogin'] == true) {
        throw AuthException('SOCIAL_REAUTH_REQUIRED', {});
      }
      await _accept(result, remember);
      return result['isNewUser'] == true;
    } on SocialIdentityException catch (e) {
      throw AuthException(e.code, {});
    }
  }

  Future<Map<String, dynamic>> startPhoneSignup(String phone) async => _request(
    '/auth/v2/signup/start',
    body: {'phone': phone, 'device': await device()},
  );

  Map<String, dynamic> _signupTicket(Map<String, dynamic> value) => {
    'transactionId': value['transactionId'],
    'transactionToken': value['transactionToken'],
  };

  Future<Map<String, dynamic>> resendPhoneSignup(
    Map<String, dynamic> value,
  ) async {
    final result = await _request(
      '/auth/v2/signup/resend',
      body: _signupTicket(value),
    );
    return {...value, ...result};
  }

  Future<Map<String, dynamic>> verifyPhoneSignup(
    Map<String, dynamic> value,
    String code,
  ) => _request(
    '/auth/v2/signup/verify',
    body: {..._signupTicket(value), 'code': code},
  );

  Future<void> invalidatePhoneSignup(Map<String, dynamic> value) async {
    await _request('/auth/v2/signup/invalidate', body: _signupTicket(value));
  }

  Future<void> completePhoneSignup(
    Map<String, dynamic> grant,
    Map<String, dynamic> profile,
  ) async {
    final result = await _request(
      '/auth/v2/signup/complete',
      body: {
        ..._signupTicket(grant),
        'documentsDigest': grant['documentsDigest'],
        'password': profile['password'],
        'confirmPassword': profile['confirmPassword'],
        'displayName': profile['displayName'],
        'defaultRelationship': profile['defaultRelationship'],
        'acceptedTerms': profile['acceptedTerms'],
        'device': await device(),
      },
    );
    if (result['requiresLogin'] == true) {
      throw AuthException('ACCOUNT_ALREADY_CREATED', {});
    }
    await _accept(result, true);
  }

  Future<Map<String, dynamic>> accountSecurity({
    bool allowLegacy = false,
  }) async {
    try {
      return await _request('/auth/v2/security', authorized: true);
    } on AuthException catch (error) {
      if (!_securityV2Unavailable(error)) rethrow;
      if (!allowLegacy) throw AuthException('AUTH_V2_UNAVAILABLE', {});
      return {
        ...await _request('/auth/me', authorized: true),
        'legacySecurity': true,
      };
    }
  }

  bool _securityV2Unavailable(AuthException error) =>
      error.code == 'HTTP_404' || error.code == 'AUTH_V2_UNAVAILABLE';

  Future<Map<String, dynamic>> providerProof(String provider) async {
    final challenge = provider == 'apple'
        ? await _request('/auth/social/apple/challenge', body: {})
        : null;
    try {
      final proof = await _socialIdentityProvider(
        provider,
        challenge?['nonce'] as String?,
      );
      return {
        'provider': provider,
        'idToken': proof['idToken'],
        if (proof['authorizationCode'] != null)
          'authorizationCode': proof['authorizationCode'],
        if (challenge != null) 'challenge': challenge['challenge'],
        'device': await device(),
      };
    } on SocialIdentityException catch (e) {
      throw AuthException(e.code, {});
    }
  }

  Future<Map<String, dynamic>> reauthenticate(
    String action, {
    String? target,
    String? password,
    String? provider,
  }) async => _request(
    '/auth/v2/reauth',
    authorized: true,
    body: {
      'action': action,
      'target': ?target,
      'currentPassword': ?password,
      if (provider != null) 'providerCredential': await providerProof(provider),
    },
  );

  Future<Map<String, dynamic>> startIdentifier(
    Map<String, dynamic> grant,
    String kind,
  ) => _request(
    '/auth/v2/$kind/start',
    authorized: true,
    body: _signupTicket(grant),
  );

  Future<Map<String, dynamic>> resendIdentifier(
    Map<String, dynamic> grant,
    String kind,
  ) => _request(
    '/auth/v2/$kind/resend',
    authorized: true,
    body: _signupTicket(grant),
  );

  Future<void> verifyIdentifier(
    Map<String, dynamic> grant,
    String kind,
    String code,
  ) async {
    final result = await _request(
      '/auth/v2/$kind/verify',
      authorized: true,
      body: {..._signupTicket(grant), 'code': code},
    );
    _generation++;
    _profileRevision++;
    await _accept(result, _remember);
  }

  Future<void> setupPassword(
    Map<String, dynamic> grant,
    String password,
    String confirmation,
  ) async {
    final result = await _request(
      '/auth/v2/password/setup',
      authorized: true,
      body: {
        ..._signupTicket(grant),
        'newPassword': password,
        'confirmPassword': confirmation,
        'device': await device(),
      },
    );
    _generation++;
    _profileRevision++;
    await _accept(result, _remember);
  }

  Future<void> changeProvider(
    Map<String, dynamic> grant,
    String provider, {
    required bool link,
  }) async {
    await _request(
      '/auth/v2/providers/${link ? 'link' : 'unlink'}',
      authorized: true,
      body: {
        ..._signupTicket(grant),
        if (link || provider == 'apple')
          'credential': await providerProof(provider),
        if (!link) 'provider': provider,
      },
    );
  }

  Future<void> deleteVerifiedAccount(
    Map<String, dynamic> grant, {
    required bool appleLinked,
  }) async {
    await _request(
      '/auth/v2/account/delete',
      authorized: true,
      body: {
        ..._signupTicket(grant),
        if (appleLinked) 'appleCredential': await providerProof('apple'),
      },
    );
    await clear();
  }

  Future<Map<String, dynamic>> startRecovery(String identifier) async =>
      _request(
        '/auth/v2/recovery/start',
        body: {'identifier': identifier, 'device': await device()},
      );

  Future<Map<String, dynamic>> resendRecovery(
    Map<String, dynamic> ticket,
  ) async => _request(
    '/auth/v2/recovery/resend',
    body: {..._signupTicket(ticket), 'device': await device()},
  );

  Future<Map<String, dynamic>> verifyRecovery(
    Map<String, dynamic> ticket,
    String code,
  ) async => _request(
    '/auth/v2/recovery/verify',
    body: {..._signupTicket(ticket), 'code': code, 'device': await device()},
  );

  Future<Map<String, dynamic>> recoveryEmail(Map<String, dynamic> ticket) =>
      _request('/auth/v2/recovery/email/start', body: _signupTicket(ticket));

  Future<void> verifyRecoveryEmail(
    Map<String, dynamic> ticket,
    String code,
  ) async {
    await _request(
      '/auth/v2/recovery/email/verify',
      body: {..._signupTicket(ticket), 'code': code},
    );
  }

  Future<void> verifyRecoveryProvider(
    Map<String, dynamic> ticket,
    String provider,
  ) async {
    Map<String, dynamic>? challenge;
    if (provider == 'apple') {
      challenge = await _request('/auth/social/apple/challenge', body: {});
    }
    try {
      final credential = await _socialIdentityProvider(
        provider,
        challenge?['nonce'] as String?,
      );
      await _request(
        '/auth/v2/recovery/provider',
        body: {
          ..._signupTicket(ticket),
          'provider': provider,
          'idToken': credential['idToken'],
          if (credential['authorizationCode'] != null)
            'authorizationCode': credential['authorizationCode'],
          if (challenge != null) 'challenge': challenge['challenge'],
          'device': await device(),
        },
      );
    } on SocialIdentityException catch (e) {
      throw AuthException(e.code, {});
    }
  }

  Future<void> completeRecovery(
    Map<String, dynamic> ticket,
    String password,
    String confirmation,
  ) async {
    await _request(
      '/auth/v2/recovery/complete',
      body: {
        ..._signupTicket(ticket),
        'newPassword': password,
        'confirmPassword': confirmation,
      },
    );
    await clear();
  }

  Future<Map<String, dynamic>> resend(Map<String, dynamic> challenge) async =>
      demoMode
      ? _demoChallenge()
      : _request(
          '/auth/register/resend',
          body: {
            'verificationId': challenge['verificationId'],
            'registrationToken': challenge['registrationToken'],
          },
        );
  Future<void> verify(
    Map<String, dynamic> challenge,
    String code, {
    bool remember = true,
  }) async {
    if (demoMode) {
      if (_pendingRegistration == null) {
        throw AuthException('REGISTRATION_CHALLENGE_INVALID', {});
      }
      if (DateTime.parse(challenge['expiresAt'] as String)
          .isBefore(DateTime.now())) {
        throw AuthException('OTP_EXPIRED', {});
      }
      if (code != '123456') throw AuthException('OTP_INVALID', {});
      final fields = Map<String, Object?>.from(_pendingRegistration!);
      fields['role'] =
          fields.remove('defaultRelationship') ??
          fields.remove('relationship') ??
          'other_guardian';
      fields['fullName'] = fields.remove('displayName') ?? fields['fullName'];
      fields.remove('acceptedTerms');
      fields.remove('consents');
      await DemoStore.instance.register(fields);
      _setDemoUser();
      _pendingRegistration = null;
      return;
    }
    final data = await _request(
      '/auth/register/verify',
      body: {
        'verificationId': challenge['verificationId'],
        'registrationToken': challenge['registrationToken'],
        'code': code,
        'rememberMe': remember,
        'device': await device(),
      },
    );
    await _accept(data, remember);
  }

  Future<void> login(
    String account,
    String password, {
    bool remember = true,
  }) async {
    if (demoMode) {
      if (!await DemoStore.instance.login(account, password)) {
        throw AuthException('INVALID_CREDENTIALS', {});
      }
      _setDemoUser();
      return;
    }
    final data = await _request(
      '/auth/login',
      body: {
        if (account.contains('@'))
          'email': account.trim()
        else
          'phone': account.trim(),
        'password': password,
        'rememberMe': remember,
        'device': await device(),
      },
    );
    await _accept(data, remember);
  }

  void _setDemoUser() {
    user = DemoStore.instance.parent..remove('password');
    user!['relationship'] = user!['role'];
  }

  Future<void> _accept(
    Map<String, dynamic> data,
    bool remember, {
    int? refreshProfileRevision,
  }) async {
    final generation = _generation;
    if (remember) {
      await _storage.write(
        key: 'auth.refresh',
        value: data['refreshToken'] as String,
      );
    } else {
      await _storage.delete(key: 'auth.refresh');
    }
    if (generation != _generation) throw AuthException('SESSION_CHANGED', {});
    _access = data['accessToken'] as String;
    _refresh = data['refreshToken'] as String;
    _remember = remember;
    final profile = data['user'] as Map<String, dynamic>?;
    if (profile == null) return;
    final current = user;
    if (refreshProfileRevision != null &&
        current != null &&
        current['id'] == profile['id']) {
      if (refreshProfileRevision != _profileRevision) return;
      if (current.containsKey('avatarUrl')) {
        user = {...profile, 'avatarUrl': current['avatarUrl']};
        return;
      }
    }
    user = profile;
  }

  Future<Map<String, dynamic>> currentUser() async {
    if (demoMode) {
      if (!signedIn) throw AuthException('SESSION_EXPIRED', {});
      _setDemoUser();
      return user!;
    }
    final generation = _generation;
    final revision = _profileRevision;
    final read = ++_profileRead;
    try {
      final result = await _request('/auth/me', authorized: true);
      if (generation != _generation) {
        throw AuthException('SESSION_EXPIRED', {});
      }
      // A GET started before a save must not replace the newer saved profile.
      if (revision != _profileRevision || read < _appliedProfileRead) {
        return user ?? result;
      }
      _appliedProfileRead = read;
      user = result;
      await DemoStore.instance.updateAuthenticatedProfile(result);
      return result;
    } on AuthException catch (error) {
      if (generation == _generation &&
          revision == _profileRevision &&
          read >= _appliedProfileRead &&
          _invalidSession(error.code)) {
        await clear();
      }
      rethrow;
    }
  }

  Future<void> refresh() =>
      _refreshing ??= _doRefresh().whenComplete(() => _refreshing = null);

  /// Access token for the child APIs (see AuthorizedClient), refreshed when it
  /// expires within a minute. Null when signed out or in demo mode.
  Future<String?> accessToken() async {
    if (demoMode || _access == null) return null;
    if (_expiresSoon(_access!) && _refresh != null) {
      try {
        await refresh();
      } on AuthException {
        // The request goes out with the old token and gets a 401.
      }
    }
    return _access;
  }

  static bool _expiresSoon(String jwt) {
    try {
      final payload = jsonDecode(
        utf8.decode(base64Url.decode(base64Url.normalize(jwt.split('.')[1]))),
      );
      final expiry = DateTime.fromMillisecondsSinceEpoch(
        (payload['exp'] as int) * 1000,
      );
      return expiry.isBefore(DateTime.now().add(const Duration(minutes: 1)));
    } catch (_) {
      return false;
    }
  }

  bool _invalidSession(String code) => const {
    'REFRESH_TOKEN_INVALID',
    'REFRESH_TOKEN_REUSED',
    'SESSION_REVOKED',
    'SESSION_EXPIRED',
    'ACCOUNT_UNAVAILABLE',
    'ACCOUNT_LOCKED',
    'ACCESS_TOKEN_INVALID',
    'ACCESS_TOKEN_EXPIRED',
  }.contains(code);
  Future<void> _doRefresh() async {
    if (demoMode) {
      await currentUser();
      return;
    }
    final generation = _generation;
    final revision = _profileRevision;
    if (_refresh == null) throw AuthException('SESSION_EXPIRED', {});
    try {
      final data = await _request(
        '/auth/refresh',
        body: {'refreshToken': _refresh},
      );
      if (generation != _generation) return;
      await _accept(data, _remember, refreshProfileRevision: revision);
    } on AuthException catch (e) {
      if (generation == _generation && _invalidSession(e.code)) await clear();
      rethrow;
    }
  }

  Future<bool> restore() async {
    if (demoMode) return false;
    _refresh = await _storage.read(key: 'auth.refresh');
    if (_refresh == null) return false;
    try {
      await refresh();
      user = await _request('/auth/me', authorized: true);
      return true;
    } on AuthException catch (e) {
      if (_invalidSession(e.code)) await clear();
      return false;
    }
  }

  Future<Map<String, dynamic>> updateProfile({
    required String displayName,
    required String defaultRelationship,
  }) async {
    if (demoMode) {
      await DemoStore.instance.saveParent({
        'fullName': displayName.trim(),
        'role': defaultRelationship,
      });
      _setDemoUser();
      return user!;
    }
    final revision = _profileRevision;
    final result = await _request(
      '/auth/me',
      authorized: true,
      method: 'PATCH',
      body: {
        'displayName': displayName.trim(),
        'defaultRelationship': defaultRelationship,
      },
    );
    if (user == null) throw AuthException('SESSION_CHANGED', {});
    if (result['id'] != user!['id']) {
      throw AuthException('SERVER_RESPONSE_INVALID', {});
    }
    if (revision != _profileRevision && user!.containsKey('avatarUrl')) {
      result['avatarUrl'] = user!['avatarUrl'];
    }
    _profileRevision++;
    user = result;
    await DemoStore.instance.updateAuthenticatedProfile(result);
    return result;
  }

  static final _avatarPath = RegExp(
    r'^/(?:auth/me|children/[0-9a-fA-F-]{36})/avatar(?:\?v=[0-9a-f]{32})?$',
  );

  Future<Uint8List?> loadAvatar(String path) async {
    if (!_avatarPath.hasMatch(path)) return null;
    return (await _avatarRequest('GET', path)).bodyBytes;
  }

  Future<String?> saveAvatar(String path, Uint8List? image) async {
    if (!_avatarPath.hasMatch(path)) {
      throw AuthException('SERVER_RESPONSE_INVALID', {});
    }
    final response = await _avatarRequest(
      image == null ? 'DELETE' : 'PUT',
      path,
      image: image,
    );
    final Object? result;
    try {
      result = jsonDecode(response.body);
    } on FormatException {
      throw AuthException('SERVER_RESPONSE_INVALID', {});
    }
    if (result is! Map || !result.containsKey('avatarUrl')) {
      throw AuthException('SERVER_RESPONSE_INVALID', {});
    }
    final url = result['avatarUrl'];
    if (image == null && url == null) return null;
    if (image == null ||
        url is! String ||
        !_avatarPath.hasMatch(url) ||
        Uri.parse(url).path != Uri.parse(path).path) {
      throw AuthException('SERVER_RESPONSE_INVALID', {});
    }
    return url;
  }

  Future<void> updateAccountAvatar(Uint8List? image) async {
    final generation = _generation;
    final previous = _accountAvatarWrite;
    final operation = () async {
      if (previous != null) {
        try {
          await previous;
        } catch (_) {
          // A failed update must not prevent the next choice from being saved.
        }
      }
      if (generation != _generation || user == null) {
        throw AuthException('SESSION_CHANGED', {});
      }
      final url = await saveAvatar('/auth/me/avatar', image);
      if (generation != _generation || user == null) {
        throw AuthException('SESSION_CHANGED', {});
      }
      _profileRevision++;
      user = {...user!, 'avatarUrl': url};
      await DemoStore.instance.updateAuthenticatedProfile({
        ...user!,
        'avatar_base64': null,
      });
    }();
    _accountAvatarWrite = operation;
    try {
      await operation;
    } finally {
      if (identical(_accountAvatarWrite, operation)) _accountAvatarWrite = null;
    }
  }

  Future<http.Response> _avatarRequest(
    String method,
    String path, {
    Uint8List? image,
    bool retry = true,
  }) async {
    if (!signedIn || demoMode) throw AuthException('SESSION_EXPIRED', {});
    final generation = _generation;
    final uri = Uri.parse('$baseUrl$path');
    try {
      final token = await accessToken();
      if (generation != _generation) throw AuthException('SESSION_CHANGED', {});
      final request = image == null
          ? http.Request(method, uri)
          : (http.MultipartRequest(method, uri)
              ..files.add(
                http.MultipartFile.fromBytes('file', image, filename: 'avatar'),
              ));
      if (token != null) request.headers['Authorization'] = 'Bearer $token';
      final response = await _client
          .send(request)
          .then(http.Response.fromStream)
          .timeout(const Duration(seconds: 30));
      if (generation != _generation) throw AuthException('SESSION_CHANGED', {});
      if (response.statusCode < 200 || response.statusCode >= 300) {
        Object? body;
        try {
          body = jsonDecode(response.body);
        } on FormatException {
          // A proxy can return an empty or non-JSON response.
        }
        final error = body is Map ? body['error'] : null;
        final code = error is Map && error['code'] is String
            ? error['code'] as String
            : 'HTTP_${response.statusCode}';
        if (retry && code == 'ACCESS_TOKEN_EXPIRED' && _refresh != null) {
          await refresh();
          if (generation != _generation) {
            throw AuthException('SESSION_CHANGED', {});
          }
          return await _avatarRequest(method, path, image: image, retry: false);
        }
        throw AuthException(code, {});
      }
      return response;
    } on TimeoutException {
      throw AuthException('NETWORK_ERROR', {});
    } on http.ClientException {
      throw AuthException('NETWORK_ERROR', {});
    }
  }

  Future<void> changePassword({
    required String currentPassword,
    required String newPassword,
  }) async {
    if (demoMode) {
      if (DemoStore.instance.parent['password'] != currentPassword) {
        throw AuthException('INVALID_CREDENTIALS', {});
      }
      await DemoStore.instance.saveParent({'password': newPassword});
      _setDemoUser();
      return;
    }
    final passwords = {
      'currentPassword': currentPassword,
      'newPassword': newPassword,
    };
    final Map<String, dynamic> result;
    try {
      result = await _request(
        '/auth/v2/password/change',
        body: {
          ...passwords,
          'confirmPassword': newPassword,
          'device': await device(),
        },
        authorized: true,
      );
    } on AuthException catch (error) {
      if (!_securityV2Unavailable(error)) rethrow;
      final profile = await _request('/auth/me', authorized: true);
      final email = profile['email'] as String?;
      final account = email != null && email.isNotEmpty
          ? email
          : profile['phone'] as String?;
      final remember = _remember;
      await _request(
        '/auth/change-password',
        body: passwords,
        authorized: true,
      );
      // The legacy endpoint revokes the current session and returns 204.
      await clear();
      if (account == null || account.isEmpty) {
        throw AuthException('PASSWORD_CHANGED_LOGIN_REQUIRED', {});
      }
      try {
        await login(account, newPassword, remember: remember);
      } on AuthException catch (error) {
        if (error.code == 'SESSION_CHANGED') rethrow;
        throw AuthException('PASSWORD_CHANGED_LOGIN_REQUIRED', {});
      }
      return;
    }
    // The server replaced this session. Ignore responses from its predecessor,
    // including a refresh that failed after password change committed.
    _generation++;
    _profileRevision++;
    _access = result['accessToken'] as String;
    _refresh = result['refreshToken'] as String;
    user = result['user'] as Map<String, dynamic>? ?? user;
    await _accept(result, _remember);
  }

  Future<bool> logout() async {
    if (demoMode) {
      await clear();
      return true;
    }
    // Invalidate memory immediately; an old token can revoke its rotated session.
    final pending = _refreshing;
    final token = _refresh;
    await clear();
    try {
      await pending;
    } catch (_) {
      /* Session may already be invalid. */
    }
    if (token == null) return true;
    try {
      await _request('/auth/logout', body: {'refreshToken': token});
      return true;
    } on AuthException {
      return false;
    }
  }

  Future<void> clear() async {
    _generation++;
    _accountAvatarWrite = null;
    _access = null;
    _refresh = null;
    user = null;
    if (demoMode) {
      _pendingRegistration = null;
      await DemoStore.instance.logout();
      return;
    }
    await _storage.delete(key: 'auth.refresh');
  }
}
