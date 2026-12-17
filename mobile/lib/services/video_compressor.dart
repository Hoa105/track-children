import 'package:flutter/foundation.dart';
import 'package:image_picker/image_picker.dart';
import 'package:video_compress/video_compress.dart';

const int _skipCompressThresholdBytes = 3 * 1024 * 1024;

/// Nén video trước khi upload để giảm dung lượng qua Cloudflare Tunnel.
/// Trả về [file] gốc nếu đang chạy Web, test, video đã nhỏ, hoặc nén lỗi.
Future<XFile> compressVideoForUpload(XFile file) async {
  if (kIsWeb || file.path.isEmpty) return file;
  try {
    final originalSize = await file.length();
    if (originalSize <= _skipCompressThresholdBytes) return file;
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
