import 'package:flutter/foundation.dart';

const videoUploadTimingEnabled = bool.fromEnvironment('VIDEO_UPLOAD_TIMING');

void logVideoUploadTiming(
  String stage,
  Stopwatch? watch, {
  int? attempt,
  int? bytes,
  int? status,
}) {
  if (watch == null) return;
  debugPrint(
    [
      '[VIDEO_UPLOAD_TIMING]',
      'stage=$stage',
      'ms=${watch.elapsedMilliseconds}',
      if (attempt != null) 'attempt=$attempt',
      if (bytes != null) 'bytes=$bytes',
      if (status != null) 'status=$status',
    ].join(' '),
  );
}
