import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:http/http.dart' as http;

import '../models/activity.dart';
import '../models/video_insight.dart';
import 'api_config.dart';
import 'auth_service.dart';
import 'authorized_client.dart';
import 'vaccination_remote.dart';
import 'video_upload_timing.dart';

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

  Future<VideoInsight> retry(
    VaccinationAccount account,
    VideoInsight previous, {
    required List<int> video,
    required String filename,
  });
}

/// REST client for backend/app/features/diary_ai/router.py.
class VideoInsightApi implements VideoInsightRemote {
  VideoInsightApi({http.Client? client, String? baseUrl, String? uploadBaseUrl})
    : _client = client ?? AuthorizedClient(),
      _baseUrl = baseUrl ?? rootApiBaseUrl,
      _uploadBaseUrl = uploadBaseUrl != null
          ? normalizeVideoUploadBaseUrl(uploadBaseUrl)
          : baseUrl == null && !kIsWeb
          ? configuredVideoUploadBaseUrl
          : null;

  final http.Client _client;
  final String _baseUrl;
  final String? _uploadBaseUrl;

  bool get usesDirectUpload =>
      _uploadBaseUrl != null && _uploadBaseUrl != _baseUrl;

  Uri _uri(
    VaccinationAccount account, {
    String suffix = '',
    String? origin,
  }) => Uri.parse(
    '${origin ?? _baseUrl}/children/${account.childId}/diary/video-insights$suffix',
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
    if (response.statusCode >= 300) {
      var message = 'HTTP ${response.statusCode}';
      try {
        final body = jsonDecode(utf8.decode(response.bodyBytes));
        if (body is Map && body['detail'] is String) {
          message = body['detail'] as String;
        }
      } on FormatException {
        // Proxies can return a plain-text error or an empty response.
      }
      throw ApiException(response.statusCode, message);
    }
    return VideoInsight.fromJson(
      jsonDecode(utf8.decode(response.bodyBytes)) as Map<String, dynamic>,
    );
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
  }) => _upload(account, video, filename, {
    'note': note,
    'activity': jsonEncode({
      'id': activity.id,
      'title': activity.name,
      'group': activityAiGroups[activity.groupId],
      'ageFromMonths': activity.minMonths,
      'ageToMonths': activity.maxMonths,
      'guide': [for (final (title, text) in guide) {'title': title, 'text': text}],
    }),
  });

  @override
  Future<VideoInsight> retry(
    VaccinationAccount account,
    VideoInsight previous, {
    required List<int> video,
    required String filename,
  }) async {
    final finishedAt = previous.finishedAt;
    if (finishedAt == null || !previous.retryable) {
      throw ApiException(409, 'Video này chưa thể thử phân tích lại');
    }
    return _upload(account, video, filename, {
      'retry_insight_id': previous.id,
      'retry_finished_at': finishedAt.toUtc().toIso8601String(),
    });
  }

  Future<VideoInsight> _upload(
    VaccinationAccount account, List<int> video, String filename, Map<String, String> fields,
  ) async {
    const maxAttempts = 3;
    for (var attempt = 0; attempt < maxAttempts; attempt++) {
      final watch = videoUploadTimingEnabled ? (Stopwatch()..start()) : null;
      final uri = _uri(account, origin: _uploadBaseUrl);
      final request =
          (watch == null
                ? http.MultipartRequest('POST', uri)
                : _TimedMultipartRequest(uri, watch, attempt + 1))
            // Legacy dev header; the backend authenticates via AuthorizedClient (JWT).
            ..headers['X-User-Id'] = account.userId
            ..fields['consent'] = 'true'
            ..fields.addAll(fields)
            ..files.add(
              http.MultipartFile.fromBytes('video', video, filename: filename),
            );
      if (_uploadBaseUrl != null) request.followRedirects = false;
      if (!kIsWeb) {
        request.headers['User-Agent'] = 'TrackChildrenMobile/1.0';
      }
      try {
        logVideoUploadTiming(
          'http_start',
          watch,
          attempt: attempt + 1,
          bytes: video.length,
        );
        return await _decode(
          _client.send(request).then((response) async {
            logVideoUploadTiming(
              'http_headers',
              watch,
              attempt: attempt + 1,
              status: response.statusCode,
            );
            final buffered = await http.Response.fromStream(response);
            logVideoUploadTiming('http_body', watch, attempt: attempt + 1);
            return buffered;
          }),
          const Duration(minutes: 3),
        );
      } on ApiException catch (e) {
        logVideoUploadTiming(
          'http_error',
          watch,
          attempt: attempt + 1,
          status: e.statusCode,
        );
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
          _uri(account, suffix: '/$insightId'),
          headers: {
            'X-User-Id': account.userId,
            if (!kIsWeb) 'User-Agent': 'TrackChildrenMobile/1.0',
          },
        ),
        const Duration(seconds: 8),
      );
}

class _TimedMultipartRequest extends http.MultipartRequest {
  _TimedMultipartRequest(Uri uri, this._watch, this._attempt)
    : super('POST', uri);

  final Stopwatch _watch;
  final int _attempt;

  @override
  http.ByteStream finalize() => http.ByteStream(
    super.finalize().transform(
      StreamTransformer<List<int>, List<int>>.fromHandlers(
        handleDone: (sink) {
          logVideoUploadTiming('body_stream_end', _watch, attempt: _attempt);
          sink.close();
        },
      ),
    ),
  );
}
