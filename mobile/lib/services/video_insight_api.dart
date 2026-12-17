import 'dart:convert';

import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:http/http.dart' as http;

import '../models/activity.dart';
import '../models/video_insight.dart';
import 'api_config.dart';
import 'auth_service.dart';
import 'authorized_client.dart';
import 'vaccination_remote.dart';

/// AI group codes used by the backend (backend/app/features/diary_ai/criteria.py).
const activityAiGroups = <String, String>{
  'g0': 'gross_motor',
  'g1': 'fine_motor',
  'g2': 'language',
  'g3': 'cognitive_social',
  'g4': 'music',
  'g5': 'storytelling',
};

/// Abstraction over [VideoInsightApi] so screens can be tested without HTTP.
abstract class VideoInsightRemote {
  Future<VideoInsight> submit(
    VaccinationAccount account, {
    required List<int> video,
    required String filename,
    required ChildActivity activity,
    required List<(String, String)> guide,
    required String note,
  });

  Future<VideoInsight> fetch(VaccinationAccount account, String insightId);
}

/// REST client for backend/app/features/diary_ai/router.py.
class VideoInsightApi implements VideoInsightRemote {
  VideoInsightApi({http.Client? client, String? baseUrl})
    : _client = client ?? AuthorizedClient(),
      _baseUrl = baseUrl ?? rootApiBaseUrl;

  final http.Client _client;
  final String _baseUrl;

  Uri _uri(VaccinationAccount account, [String suffix = '']) => Uri.parse(
    '$_baseUrl/children/${account.childId}/diary/video-insights$suffix',
  );

  Future<VideoInsight> _decode(
    Future<http.Response> request,
    Duration timeout,
  ) async {
    final http.Response response;
    try {
      response = await request.timeout(timeout);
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
    return VideoInsight.fromJson(body as Map<String, dynamic>);
  }

  static bool _isTransient(ApiException e) =>
      e.statusCode == 0 ||
      e.statusCode == 502 ||
      e.statusCode == 503 ||
      e.statusCode == 504;

  @override
  Future<VideoInsight> submit(
    VaccinationAccount account, {
    required List<int> video,
    required String filename,
    required ChildActivity activity,
    required List<(String, String)> guide,
    required String note,
  }) async {
    const maxAttempts = 3;
    for (var attempt = 0; attempt < maxAttempts; attempt++) {
      final request = http.MultipartRequest('POST', _uri(account))
        // Legacy dev header; the backend authenticates via AuthorizedClient (JWT).
        ..headers['X-User-Id'] = account.userId
        ..fields['consent'] = 'true'
        ..fields['note'] = note
        ..fields['activity'] = jsonEncode({
          'id': activity.id,
          'title': activity.name,
          'group': activityAiGroups[activity.groupId],
          'ageFromMonths': activity.minMonths,
          'ageToMonths': activity.maxMonths,
          'guide': [
            for (final (title, text) in guide) {'title': title, 'text': text},
          ],
        })
        ..files.add(
          http.MultipartFile.fromBytes('video', video, filename: filename),
        );
      if (!kIsWeb) {
        request.headers['User-Agent'] = 'TrackChildrenMobile/1.0';
      }
      try {
        return await _decode(
          _client.send(request).then(http.Response.fromStream),
          const Duration(minutes: 3),
        );
      } on ApiException catch (e) {
        if (e.statusCode == 401 &&
            attempt == 0 &&
            AuthService.instance.signedIn) {
          try {
            await AuthService.instance.refresh();
          } on AuthException {
            // Fall through to retry or rethrow on next failure.
          }
          continue;
        }
        if (_isTransient(e) && attempt < maxAttempts - 1) {
          await Future<void>.delayed(Duration(seconds: 2 * (attempt + 1)));
          continue;
        }
        rethrow;
      }
    }
    throw StateError('Unreachable');
  }

  @override
  Future<VideoInsight> fetch(VaccinationAccount account, String insightId) =>
      _decode(
        _client.get(
          _uri(account, '/$insightId'),
          headers: {
            'X-User-Id': account.userId,
            if (!kIsWeb) 'User-Agent': 'TrackChildrenMobile/1.0',
          },
        ),
        const Duration(seconds: 8),
      );
}
