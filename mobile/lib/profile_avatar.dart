import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';

import 'services/auth_service.dart';
import 'services/demo_store.dart';

class AccountAvatar extends StatelessWidget {
  const AccountAvatar({super.key, required this.fallback});

  final Widget fallback;

  @override
  Widget build(BuildContext context) {
    final store = DemoStore.instance;
    return ListenableBuilder(
      listenable: store,
      builder: (context, _) {
        final avatar = store.accountAvatar;
        return ProfileAvatar(
          url: avatar.url,
          base64Data: avatar.base64,
          fallback: fallback,
        );
      },
    );
  }
}

class ChildAvatar extends StatelessWidget {
  const ChildAvatar({super.key, required this.childId, required this.fallback});

  final String? childId;
  final Widget fallback;

  @override
  Widget build(BuildContext context) {
    final store = DemoStore.instance;
    return ListenableBuilder(
      listenable: store,
      builder: (context, _) {
        final avatar = store.childAvatar(childId);
        return ProfileAvatar(
          url: avatar.url,
          base64Data: avatar.base64,
          fallback: fallback,
        );
      },
    );
  }
}

class ProfileAvatar extends StatelessWidget {
  const ProfileAvatar({
    super.key,
    this.url,
    this.base64Data,
    this.preview,
    required this.fallback,
  });

  final String? url;
  final String? base64Data;
  final Uint8List? preview;
  final Widget fallback;

  @override
  Widget build(BuildContext context) {
    if (preview != null) return _avatarImage(preview!, fallback);
    final auth = AuthService.instance;
    if (url case final String path when path.isNotEmpty && auth.signedIn) {
      return _RemoteAvatar(
        key: ValueKey((auth, auth.user?['id'], path)),
        path: path,
        fallback: fallback,
      );
    }
    try {
      if (base64Data case final String encoded when encoded.isNotEmpty) {
        return _avatarImage(base64Decode(encoded), fallback);
      }
    } on FormatException {
      // An older cache may contain an unreadable avatar.
    }
    return Center(child: fallback);
  }
}

Widget _avatarImage(Uint8List bytes, Widget fallback) => ClipOval(
  child: Image.memory(
    bytes,
    fit: BoxFit.cover,
    width: double.infinity,
    height: double.infinity,
    errorBuilder: (_, _, _) => Center(child: fallback),
  ),
);

class _RemoteAvatar extends StatefulWidget {
  const _RemoteAvatar({super.key, required this.path, required this.fallback});

  final String path;
  final Widget fallback;

  @override
  State<_RemoteAvatar> createState() => _RemoteAvatarState();
}

class _RemoteAvatarState extends State<_RemoteAvatar> {
  late final _image = AuthService.instance.loadAvatar(widget.path);

  @override
  Widget build(BuildContext context) => FutureBuilder<Uint8List?>(
    future: _image,
    builder: (context, snapshot) {
      final bytes = snapshot.data;
      return bytes == null
          ? Center(child: widget.fallback)
          : _avatarImage(bytes, widget.fallback);
    },
  );
}
