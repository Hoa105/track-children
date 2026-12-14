import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:video_player/video_player.dart';

import '../../app_colors.dart';
import '../../services/demo_store.dart';

const _caption = TextStyle(
  fontSize: 12,
  height: 1.5,
  color: JournalColors.textSecondary,
);

bool _hasLocalFile(Map media) =>
    !kIsWeb &&
    media['path'] != null &&
    File(media['path'] as String).existsSync();

/// A diary photo / video (`media` item of a journal entry): the copy on this
/// device when there is one, else a time-limited link from the backend.
/// Videos play right in the tile; [JournalVideoScreen] shows them full screen.
class JournalMediaTile extends StatefulWidget {
  const JournalMediaTile({
    super.key,
    required this.childId,
    required this.entryId,
    required this.media,
    this.height = 180,
  });

  final String childId, entryId;
  final Map<String, dynamic> media;
  final double height;

  @override
  State<JournalMediaTile> createState() => _JournalMediaTileState();
}

class _JournalMediaTileState extends State<JournalMediaTile> {
  Future<String?>? _url;

  bool get _video => widget.media['type'] == 'video';

  @override
  void initState() {
    super.initState();
    _load();
    if (_video) _prepare();
  }

  @override
  void didUpdateWidget(JournalMediaTile oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.media['id'] != widget.media['id']) {
      _disposeVideo();
      _load();
      if (_video) _prepare();
    }
  }

  void _load({bool renew = false}) {
    _url = _video || _hasLocalFile(widget.media)
        ? null
        : DemoStore.instance.journalMediaUrl(
            widget.childId,
            widget.entryId,
            widget.media,
            renew: renew,
          );
  }

  Widget _message(String text, [IconData icon = Icons.image_outlined]) =>
      Container(
        height: widget.height,
        color: JournalColors.primarySoft.withValues(alpha: .6),
        alignment: Alignment.center,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(icon, color: JournalColors.primary),
            const SizedBox(height: 4),
            Text(text, style: _caption, textAlign: TextAlign.center),
          ],
        ),
      );

  Widget _image() {
    Widget error(_, _, _) => _message('Không tải được ảnh');
    // Ảnh hiện đủ, rộng hết thẻ, cao theo tỉ lệ ảnh (không cắt khung).
    // Chờ ảnh giải mã thì giữ chỗ để thẻ không bị co lại.
    Widget loading(_, Widget child, int? frame, bool sync) =>
        sync || frame != null
        ? child
        : SizedBox(height: widget.height, width: double.infinity);
    if (_hasLocalFile(widget.media)) {
      return Image.file(
        File(widget.media['path'] as String),
        width: double.infinity,
        fit: BoxFit.fitWidth,
        frameBuilder: loading,
        errorBuilder: error,
      );
    }
    return FutureBuilder<String?>(
      future: _url,
      builder: (context, snapshot) {
        if (snapshot.connectionState != ConnectionState.done) {
          return SizedBox(
            height: widget.height,
            child: const Center(child: CircularProgressIndicator()),
          );
        }
        final url = snapshot.data;
        if (url == null) {
          return _message('Cần kết nối mạng để xem ảnh', Icons.cloud_off);
        }
        return Image.network(
          url,
          width: double.infinity,
          fit: BoxFit.fitWidth,
          frameBuilder: loading,
          errorBuilder: (context, error, stack) => InkWell(
            onTap: () => setState(() => _load(renew: true)),
            child: _message(
              'Không tải được ảnh. Nhấn để thử lại',
              Icons.refresh,
            ),
          ),
        );
      },
    );
  }

  // ---- Video: phát ngay trong khung trên màn nhật ký ----

  /// Chỉ một video trong nhật ký phát cùng lúc.
  static _JournalMediaTileState? _playing;

  /// Tỉ lệ khung (rộng / cao) của video đã mở, theo id: dựng lại ô không bị
  /// nhảy kích thước.
  static final _aspect = <Object?, double>{};

  VideoPlayerController? _controller;
  Future<void>? _opening;
  String? _videoError;

  /// Mở sẵn video (chưa phát) để biết khung ngang / dọc và hiện hình đầu.
  Future<void> _prepare({bool renew = false}) => _opening ??= () async {
    _videoError = null;
    try {
      final controller = await openJournalVideo(
        widget.childId,
        widget.entryId,
        widget.media,
        renew: renew,
      );
      if (!mounted) {
        await controller.dispose();
        return;
      }
      _aspect[widget.media['id']] = controller.value.aspectRatio;
      setState(() => _controller = controller);
    } on JournalVideoException catch (e) {
      if (mounted) setState(() => _videoError = e.message);
    } finally {
      _opening = null;
    }
  }();

  Future<void> _togglePlay() async {
    final renew = _videoError != null || (_controller?.value.hasError ?? false);
    if (_controller?.value.hasError ?? false) setState(_disposeVideo);
    if (_controller == null) {
      if (_videoError != null) setState(() => _videoError = null);
      await _prepare(renew: renew);
    }
    final controller = _controller;
    if (controller == null || !mounted) return;
    controller.value.isPlaying
        ? await controller.pause()
        : await _resume(controller);
  }

  Future<void> _resume(VideoPlayerController controller) async {
    final other = _playing;
    if (other != null && other != this) await other._controller?.pause();
    _playing = this;
    if (controller.value.position >= controller.value.duration) {
      await controller.seekTo(Duration.zero);
    }
    await controller.play();
  }

  Future<void> _fullScreen() async {
    final controller = _controller;
    await controller?.pause();
    if (!mounted) return;
    await Navigator.of(context).push<void>(
      MaterialPageRoute(
        builder: (_) => JournalVideoScreen(
          childId: widget.childId,
          entryId: widget.entryId,
          media: widget.media,
          startAt: controller?.value.position ?? Duration.zero,
        ),
      ),
    );
  }

  void _disposeVideo() {
    if (_playing == this) _playing = null;
    _controller?.dispose();
    _controller = null;
    _opening = null;
    _videoError = null;
  }

  @override
  void dispose() {
    _disposeVideo();
    super.dispose();
  }

  Widget _videoContent() {
    final controller = _controller;
    if (controller == null) {
      return InkWell(
        onTap: _togglePlay,
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            if (_videoError == null)
              const CircularProgressIndicator(color: Colors.white)
            else ...[
              const Icon(Icons.refresh_rounded, size: 48, color: Colors.white),
              const SizedBox(height: 4),
              Text(
                _videoError!,
                style: const TextStyle(color: Colors.white),
                textAlign: TextAlign.center,
              ),
            ],
          ],
        ),
      );
    }
    return ValueListenableBuilder<VideoPlayerValue>(
      valueListenable: controller,
      builder: (context, value, _) => Stack(
        fit: StackFit.expand,
        children: [
          GestureDetector(
            behavior: HitTestBehavior.opaque,
            onTap: _togglePlay,
            child: VideoPlayer(controller),
          ),
          if (!value.isPlaying)
            IgnorePointer(
              child: Center(
                child: Icon(
                  value.hasError
                      ? Icons.refresh_rounded
                      : Icons.play_circle_fill_rounded,
                  size: 56,
                  color: Colors.white,
                  shadows: const [Shadow(blurRadius: 8, color: Colors.black54)],
                ),
              ),
            ),
          Positioned(
            top: 4,
            right: 4,
            child: IconButton(
              tooltip: 'Toàn màn hình',
              color: Colors.white,
              style: IconButton.styleFrom(backgroundColor: Colors.black38),
              onPressed: _fullScreen,
              icon: const Icon(Icons.fullscreen_rounded),
            ),
          ),
          Positioned(
            left: 0,
            right: 0,
            bottom: 0,
            child: VideoProgressIndicator(controller, allowScrubbing: true),
          ),
        ],
      ),
    );
  }

  /// Khung đúng tỉ lệ video, rộng hết thẻ: quay ngang → khung ngang,
  /// quay dọc → khung dọc (không giới hạn chiều cao).
  Widget _videoTile(Widget label) => LayoutBuilder(
    builder: (context, constraints) {
      final aspect =
          _controller?.value.aspectRatio ?? _aspect[widget.media['id']];
      final width = constraints.maxWidth;
      var height = widget.height;
      if (aspect != null && aspect > 0) height = width / aspect;
      return Center(
        child: ClipRRect(
          borderRadius: BorderRadius.circular(12),
          child: Container(
            color: Colors.black87,
            width: width,
            height: height,
            child: Stack(
              fit: StackFit.expand,
              children: [_videoContent(), label],
            ),
          ),
        ),
      );
    },
  );

  @override
  Widget build(BuildContext context) {
    final rejected = widget.media['rejected'] as String?;
    final label = rejected != null || widget.media['uploaded'] != true
        ? Positioned(
            left: 8,
            top: 8,
            child: Container(
              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
              decoration: BoxDecoration(
                color: Colors.black54,
                borderRadius: BorderRadius.circular(8),
              ),
              child: Text(
                rejected == null
                    ? 'Chưa tải lên máy chủ'
                    : 'Không lưu được lên máy chủ: $rejected',
                style: const TextStyle(fontSize: 11, color: Colors.white),
              ),
            ),
          )
        : const SizedBox.shrink();
    if (_video) return _videoTile(label);
    return ClipRRect(
      borderRadius: BorderRadius.circular(12),
      child: Stack(children: [_image(), label]),
    );
  }
}

class JournalVideoException implements Exception {
  const JournalVideoException(this.message);
  final String message;
}

/// Opens (initializes) a diary video: the copy on this device, else a
/// streamed backend link. Throws [JournalVideoException] with a message to show.
Future<VideoPlayerController> openJournalVideo(
  String childId,
  String entryId,
  Map media, {
  bool renew = false,
}) async {
  final VideoPlayerController controller;
  if (_hasLocalFile(media)) {
    controller = VideoPlayerController.file(File(media['path'] as String));
  } else {
    final url = await DemoStore.instance.journalMediaUrl(
      childId,
      entryId,
      Map<String, dynamic>.from(media),
      renew: renew,
    );
    if (url == null) {
      throw const JournalVideoException('Cần kết nối mạng để xem video.');
    }
    controller = VideoPlayerController.networkUrl(Uri.parse(url));
  }
  try {
    await controller.initialize();
    return controller;
  } catch (_) {
    await controller.dispose();
    throw const JournalVideoException('Không phát được video.');
  }
}

/// Plays a diary video: from this device, else streamed with a backend link.
class JournalVideoScreen extends StatefulWidget {
  const JournalVideoScreen({
    super.key,
    required this.childId,
    required this.entryId,
    required this.media,
    this.startAt = Duration.zero,
  });

  final String childId, entryId;
  final Map<String, dynamic> media;

  /// Vị trí bắt đầu (tiếp tục từ chỗ đang xem trong ô nhật ký).
  final Duration startAt;

  @override
  State<JournalVideoScreen> createState() => _JournalVideoScreenState();
}

class _JournalVideoScreenState extends State<JournalVideoScreen> {
  VideoPlayerController? _controller;
  String? _error;

  @override
  void initState() {
    super.initState();
    _open();
  }

  Future<void> _open({Duration? resumeAt, bool renew = false}) async {
    final previous = _controller;
    if (renew) {
      setState(() {
        _error = null;
        _controller = null;
      });
      await previous?.dispose();
    }
    try {
      final controller = await openJournalVideo(
        widget.childId,
        widget.entryId,
        widget.media,
        renew: renew,
      );
      if (!mounted) {
        await controller.dispose();
        return;
      }
      setState(() => _controller = controller);
      final position = resumeAt ?? widget.startAt;
      if (position > Duration.zero) {
        await controller.seekTo(position);
      }
      await controller.play();
    } on JournalVideoException catch (e) {
      if (mounted) setState(() => _error = e.message);
    }
  }

  @override
  void dispose() {
    _controller?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final controller = _controller;
    return Scaffold(
      backgroundColor: Colors.black,
      appBar: AppBar(
        backgroundColor: Colors.black,
        foregroundColor: Colors.white,
        title: const Text('Video của bé'),
      ),
      body: Center(
        child: _error != null
            ? TextButton.icon(
                onPressed: () => _open(renew: true),
                icon: const Icon(Icons.refresh),
                label: Text('$_error Thử lại'),
              )
            : controller == null
            ? const CircularProgressIndicator()
            : Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  AspectRatio(
                    aspectRatio: controller.value.aspectRatio,
                    child: GestureDetector(
                      onTap: () => setState(
                        () => controller.value.isPlaying
                            ? controller.pause()
                            : controller.play(),
                      ),
                      child: VideoPlayer(controller),
                    ),
                  ),
                  VideoProgressIndicator(controller, allowScrubbing: true),
                  ValueListenableBuilder(
                    valueListenable: controller,
                    builder: (context, value, _) => IconButton(
                      tooltip: value.hasError
                          ? 'Thử lại'
                          : (value.isPlaying ? 'Tạm dừng' : 'Phát'),
                      iconSize: 48,
                      color: Colors.white,
                      onPressed: () => value.hasError
                          ? _open(resumeAt: value.position, renew: true)
                          : value.isPlaying
                          ? controller.pause()
                          : controller.play(),
                      icon: Icon(
                        value.hasError
                            ? Icons.refresh_rounded
                            : value.isPlaying
                            ? Icons.pause_circle_rounded
                            : Icons.play_circle_rounded,
                      ),
                    ),
                  ),
                ],
              ),
      ),
    );
  }
}
