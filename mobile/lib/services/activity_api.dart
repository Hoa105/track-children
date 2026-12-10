import 'dart:convert';

import 'package:http/http.dart' as http;

import '../models/activity.dart';
import 'api_config.dart';
import 'auth_service.dart';
import 'vaccination_remote.dart';

/// Backend storage for "Đã làm" (per child) and "Yêu thích" (per parent).
abstract class ActivityRemote {
  Future<Set<String>> fetchDone(VaccinationAccount account);
  Future<void> setDone(
    VaccinationAccount account,
    String activityId,
    bool done, {
    bool legacyImport = false,
  });
  Future<Set<String>> fetchFavorites(String userId);
  Future<void> setFavorite(
    String userId,
    String activityId,
    bool favorite, {
    bool legacyImport = false,
  });
}

/// REST client for the public library and authenticated progress and favorites.
class ActivityApi implements ActivityRemote {
  ActivityApi({http.Client? client, String? baseUrl})
    : _client = client ?? http.Client(),
      _authenticate = client == null,
      _baseUrl = baseUrl ?? rootApiBaseUrl;

  static ActivityApi instance = ActivityApi();

  final http.Client _client;
  final bool _authenticate;
  final String _baseUrl;
  static const _timeout = Duration(seconds: 8);
  final _details = <String, ActivityDetail>{};
  Future<void>? _catalogRefresh;

  /// Absolute url for a backend path such as `/static/activities/g001/main.jpg`.
  String imageUrl(String path) =>
      path.startsWith('http') ? path : '$_baseUrl$path';

  Future<dynamic> _get(String path) =>
      _send(_client.get(Uri.parse('$_baseUrl$path')));

  Future<dynamic> _send(Future<http.Response> request) async {
    final http.Response response;
    try {
      response = await request.timeout(_timeout);
    } on Exception catch (e) {
      throw ApiException(0, 'Không kết nối được máy chủ ($e)');
    }
    final body = response.body.isEmpty
        ? null
        : jsonDecode(utf8.decode(response.bodyBytes));
    if (response.statusCode >= 400) {
      final detail = body is Map ? body['detail'] : null;
      throw ApiException(
        response.statusCode,
        detail is String ? detail : 'HTTP ${response.statusCode}',
      );
    }
    return body;
  }

  Future<Map<String, String>> _headers(String userId) async {
    const headers = {'Content-Type': 'application/json'};
    if (!_authenticate) return headers;
    final auth = AuthService.instance;
    if (auth.user?['id'] != userId) throw AuthException('SESSION_CHANGED', {});
    final token = await auth.accessToken();
    if (auth.user?['id'] != userId) throw AuthException('SESSION_CHANGED', {});
    if (token == null) throw AuthException('SESSION_EXPIRED', {});
    return {...headers, 'Authorization': 'Bearer $token'};
  }

  Uri _legacyImport(Uri uri, bool legacyImport) => legacyImport
      ? uri.replace(queryParameters: {'legacyImport': 'true'})
      : uri;

  Uri _progress(VaccinationAccount account, [String? activityId]) => Uri.parse(
    '$_baseUrl/children/${account.childId}/activity-progress'
    '${activityId == null ? '' : '/${Uri.encodeComponent(activityId)}'}',
  );

  Uri _favorite([String? activityId]) => Uri.parse(
    '$_baseUrl/me/activity-favorites'
    '${activityId == null ? '' : '/${Uri.encodeComponent(activityId)}'}',
  );

  @override
  Future<Set<String>> fetchDone(VaccinationAccount account) async {
    final body = await _send(
      _client.get(_progress(account), headers: await _headers(account.userId)),
    );
    return {
      for (final p in (body as List).cast<Map<String, dynamic>>())
        if (p['status'] == 'done') p['activityId'] as String,
    };
  }

  @override
  Future<void> setDone(
    VaccinationAccount account,
    String activityId,
    bool done, {
    bool legacyImport = false,
  }) async {
    await _send(
      _client.put(
        _legacyImport(_progress(account, activityId), legacyImport),
        headers: await _headers(account.userId),
        body: jsonEncode({'done': done}),
      ),
    );
  }

  @override
  Future<Set<String>> fetchFavorites(String userId) async {
    final body = await _send(
      _client.get(_favorite(), headers: await _headers(userId)),
    );
    return (body as List).cast<String>().toSet();
  }

  @override
  Future<void> setFavorite(
    String userId,
    String activityId,
    bool favorite, {
    bool legacyImport = false,
  }) async {
    final headers = await _headers(userId);
    final uri = _favorite(activityId);
    await _send(
      favorite
          ? _client.put(_legacyImport(uri, legacyImport), headers: headers)
          : _client.delete(uri, headers: headers),
    );
  }

  /// Published activities, youngest first.
  Future<List<ChildActivity>> fetchCatalog() async {
    final body = await _get('/activities') as List;
    return [
      for (final a in body.cast<Map<String, dynamic>>())
        ChildActivity.fromJson(a),
    ];
  }

  Future<void> refreshCatalog() => _catalogRefresh ??= fetchCatalog()
      .then(applyActivityCatalog)
      .whenComplete(() => _catalogRefresh = null);

  /// Steps, photos and guide of one activity; cached for the session.
  Future<ActivityDetail> fetchDetail(String id) async =>
      _details[id] ??= ActivityDetail.fromJson(
        await _get('/activities/${Uri.encodeComponent(id)}')
            as Map<String, dynamic>,
      );
}
