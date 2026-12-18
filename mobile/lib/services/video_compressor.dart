import 'package:flutter/foundation.dart';
import 'package:image_picker/image_picker.dart';
import 'package:video_compress/video_compress.dart';

const int _skipCompressThresholdBytes = 3 * 1024 * 1024;
const int _directUploadThresholdBytes = 30 * 1024 * 1024;
final _supportedOriginalVideo = RegExp(
  r'\.(mp4|mov|m4v|3gp|webm|mkv)$',
  caseSensitive: false,
);

/// Keeps supported videos up to 30 MiB for direct AI uploads. Other uploads
/// retain the smaller threshold used for Cloudflare Tunnel.
Future<XFile> compressVideoForUpload(
  XFile file, {
  bool directUpload = false,
  int? originalBytes,
}) async {
  if (kIsWeb || file.path.isEmpty) return file;
  try {
    final originalSize = originalBytes ?? await file.length();
    final threshold =
        directUpload && _supportedOriginalVideo.hasMatch(file.name)
        ? _directUploadThresholdBytes
        : _skipCompressThresholdBytes;
    if (originalSize <= threshold) return file;
    final info = await VideoCompress.compressVideo(
      file.path,
      quality: VideoQuality.MediumQuality,
      deleteOrigin: false,
      includeAudio: true,
    );
    final out = info?.file;
    if (out != null && await out.exists()) {
      final compressedSize = await out.length();
      if (compressedSize > 0 && compressedSize < originalSize) {
        return XFile(out.path, mimeType: 'video/mp4');
      }
    }
  } catch (_) {
    // Fallback an toàn về file gốc trong test hoặc khi thiết bị không hỗ trợ nén.
  }
  return file;
}
