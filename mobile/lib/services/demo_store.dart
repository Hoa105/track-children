import 'dart:async';
import 'dart:convert';
import 'dart:math';

import 'package:flutter/widgets.dart';
import 'package:flutter/scheduler.dart';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';

import 'activity_api.dart';
import 'api_config.dart';
import 'auth_service.dart';
import 'journal_api.dart';
import 'journal_media.dart';
import 'teething_api.dart';
import 'progress_review_api.dart';
import 'vaccination_remote.dart';
import 'vaccination_schedule.dart';
import 'video_insight_api.dart';
import 'who_bmi_reference.dart';
import 'growth_api.dart';
import '../models/tooth.dart';
import '../models/activity.dart';
import '../models/progress_review.dart';
import '../models/video_insight.dart';

export 'vaccination_remote.dart';

class ChildAvatarSaveException implements Exception {
  const ChildAvatarSaveException(this.childId, this.cause);
  final String childId;
  final Object cause;
}

/// Local, fictional test database. Never authenticates against a real service.
/// Vaccination records are the exception: with [vaccinationRemote] set they are
/// saved to the backend first and cached here. Diary entries are saved here
/// first and copied to the backend ([journalRemote]).
class DemoStore extends ChangeNotifier {
  DemoStore({DateTime? today})
    : _data = _DemoFixture.create(today ?? DateTime.now()) {
    onVaccineCatalogChanged = notifyListeners;
  }
  static DemoStore _instance = DemoStore();
  static DemoStore get instance => _instance;
  @visibleForTesting
  static void resetInstanceForTesting() {
    _instance = DemoStore();
  }

  /// Set in main(); null (as in tests) keeps vaccination records local only.
  static VaccinationRemote? vaccinationRemote;

  /// Null in widget tests and demo mode; otherwise persists teeth remotely.
  static TeethingRemote? teethingRemote;

  /// Set in main(); null disables AI comments on diary videos.
  static VideoInsightRemote? videoInsightRemote;

  /// Set in main(); null disables AI progress reviews across diary videos.
  static ProgressReviewRemote? progressReviewRemote;

  /// Set in main(); null (as in tests) keeps "Đã làm" / "Yêu thích" local only.
  static ActivityRemote? activityRemote;

  /// Set in main(); null (as in tests) keeps the diary on this device only.
  static JournalRemote? journalRemote;

  static const storageKey = 'synchronized_demo_v1';
  static const demoEmail = 'demo@trackchildren.vn';
  static const serverTestEmail = 'growth.parent@example.com';
  static const serverTestPassword = 'BeLonKhon2026!';
  static const password = 'TreXanh123';
  static const _cache = _DemoLocalCache(storageKey);
  Map<String, dynamic> _data;
  bool _loaded = false;
  Future<void>? _loading;
  Future<void>? _queue;
  final Map<String, int> _growthRevisions = {};
  final Map<(String, String), Future<String>> _profileImports = {};
  int _profileReads = 0;
  int _appliedProfileRead = 0;
  int _profileWrites = 0;
  late final _TeethingStore _teething = _TeethingStore(this);
  int _ownerEpoch = 0;
  int _revision = 0;
  int get revision => _revision;

  @override
  void notifyListeners() {
    _revision++;
    super.notifyListeners();
  }
  static dynamic _deepCopyValue(dynamic value) {
    if (value is Map) {
      return <String, dynamic>{
        for (final entry in value.entries)
          entry.key.toString(): _deepCopyValue(entry.value),
      };
    }
    if (value is List) {
      return <dynamic>[for (final item in value) _deepCopyValue(item)];
    }
    return value;
  }

  Map<String, dynamic> _copy(Map value) =>
      _deepCopyValue(value) as Map<String, dynamic>;
  List<Map<String, dynamic>> get _parents =>
      (_data['parents'] as List).cast<Map<String, dynamic>>();
  List<Map<String, dynamic>> get _children =>
      (_data['children'] as List).cast<Map<String, dynamic>>();
  bool get signedIn => _data['parentId'] != null;
  Map<String, dynamic> get parent => _copy(
    _parents.firstWhere(
      (p) => p['id'] == _data['parentId'],
      orElse: () => _parents.first,
    ),
  );

  ({String? url, String? base64}) get accountAvatar {
    final auth = AuthService.instance;
    final cached = _parents.where((p) => p['id'] == _data['parentId']).firstOrNull;
    final user = auth.user;
    if (user != null && !auth.demoMode) {
      final matching = user['id'] == cached?['id'] ? cached : null;
      return (
        url: (user.containsKey('avatarUrl')
            ? user['avatarUrl']
            : matching?['avatarUrl']) as String?,
        base64: matching?['avatar_base64'] as String?,
      );
    }
    return (
      url: null,
      base64: cached?['serverAccount'] == true
          ? null
          : cached?['avatar_base64'] as String?,
    );
  }

  List<Map<String, dynamic>> get children => _children
      .where((c) => c['parentId'] == _data['parentId'])
      .map(_copy)
      .toList();
  Map<String, dynamic>? get child {
    final parentId = _data['parentId'];
    final targetId = _data['childId'];
    Map<String, dynamic>? firstMatch;
    for (final c in _children) {
      if (c['parentId'] == parentId) {
        if (c['id'] == targetId) return _copy(c);
        firstMatch ??= c;
      }
    }
    return firstMatch == null ? null : _copy(firstMatch);
  }

  Map<String, dynamic>? childById(String id) {
    final found = _findChild(id);
    return found == null ? null : _copy(found);
  }

  ({String? url, String? base64}) childAvatar(String? id) {
    if (id == null) return (url: null, base64: null);
    final child =
        _findChild(id) ??
        _children
            .where(
              (c) =>
                  c['parentId'] == _data['parentId'] &&
                  (_data['serverIds'] as Map?)?[c['id']] == id,
            )
            .firstOrNull;
    return (
      url: child?['avatar_url'] as String?,
      base64: child?['avatar_base64'] as String?,
    );
  }

  // Filter before copying; do not serialize unrelated children's media/journals.
  // Internal readers must not mutate this map outside _write.
  Map<String, dynamic>? _findChild(String id) => _children
      .where((c) => c['parentId'] == _data['parentId'] && c['id'] == id)
      .firstOrNull;

  String teethingAccess(String childId) => _teething.access(childId);
  bool canViewTeething(String childId) => _teething.canView(childId);
  bool canEditTeething(String childId) => _teething.canEdit(childId);
  TeethingSyncStatus teethingSyncStatus(String childId) =>
      _teething.status(childId);
  Future<void> refreshTeethingAccess(String childId) =>
      _teething.refreshAccess(childId);

  String? childIdForName(String name) {
    final match = children.where((c) => c['full_name'] == name);
    return match.isEmpty ? null : match.first['id'] as String;
  }

  Future<void> initialize() =>
      _loaded ? Future.value() : _loading ??= _initialize();
  Future<void> _initialize() async {
    if (_loaded) return;
    final cached = await _cache.load();
    if (cached != null) {
      _sanitizeCachedData(cached);
      _data = cached;
    }
    _loaded = true;
    notifyListeners();
  }

  static void _sanitizeCachedData(Map<String, dynamic> data) {
    final children = data['children'];
    if (children is! List) return;
    for (final child in children) {
      if (child is! Map) continue;
      final vax = child['vaccinations'];
      if (vax is List) {
        child['vaccinations'] = [
          for (final item in vax)
            item is Map
                ? sanitizeVaccinationEntry(Map<String, dynamic>.from(item))
                : item,
        ];
      }
    }
  }

  Future<void> _write(void Function(Map<String, dynamic>) change) {
    final previous = _queue;
    final operation = (() async {
      if (previous != null) {
        try {
          await previous;
        } catch (_) {
          /* A failed write must not block later writes. */
        }
      }
      final next = _copy(_data);
      change(next);
      await _cache.save(next);
      if (_data['parentId'] != next['parentId']) {
        _ownerEpoch++;
        _teething.clearStatus();
      }
      _data = next;
      notifyListeners();
    })();
    _queue = operation;
    return operation.whenComplete(() {
      if (identical(_queue, operation)) _queue = null;
    });
  }

  Future<bool> login(
    String email,
    String pass, {
    bool useServer = false,
  }) async {
    await initialize();
    String normalizePhone(String value) {
      final phone = value.replaceAll(RegExp(r'[\s()-]'), '');
      return phone.startsWith('0') ? '+84${phone.substring(1)}' : phone;
    }

    final account = email.trim();
    final matches = _parents.where(
      (p) =>
          (account.contains('@')
              ? (p['email'] as String).toLowerCase() == account.toLowerCase()
              : normalizePhone(p['phone'] as String? ?? '') ==
                    normalizePhone(account)) &&
          p['password'] == pass,
    );
    if (matches.isEmpty) {
      if (!useServer) return false;
      if (_parents.any(
        (p) =>
            p.containsKey('password') &&
            p['email'].toString().toLowerCase() == email.trim().toLowerCase(),
      )) {
        return false;
      }
      await GrowthApi.instance.login(email, pass);
      final api = GrowthApi.instance;
      final owner = api.user!['id'] as String;
      final result = await api.request('GET', '/children');
      final profiles = (result['children'] as List)
          .map(
            (c) => GrowthApi.childFromApi(
              Map<String, dynamic>.from(c as Map),
              owner,
            ),
          )
          .toList();
      await _write((d) {
        (d['parents'] as List).removeWhere((p) => p['id'] == owner);
        (d['parents'] as List).add({
          'id': owner,
          'fullName': api.user!['fullName'],
          'email': email,
          'notifications': true,
          'biometric': false,
        });
        (d['children'] as List).removeWhere((c) => c['parentId'] == owner);
        (d['children'] as List).addAll(profiles);
        d['parentId'] = owner;
        d['childId'] = null;
      });
      return true;
    }
    GrowthApi.instance.clear();
    final id = matches.first['id'];
    await _write((d) {
      d['parentId'] = id;
      d['childId'] = null;
    });
    return true;
  }

  Future<void> logout() async {
    GrowthApi.instance.clear();
    await _write((d) {
      d['parentId'] = null;
      d['childId'] = null;
    });
  }

  /// Local feature cache for a server-authenticated user, without credentials.
  Future<void> bindAuthenticatedUser(Map<String, dynamic> user) => _write((d) {
    final parents = d['parents'] as List;
    final sameOwner = d['parentId'] == user['id'];
    final selectedChildId = sameOwner ? d['childId'] : null;
    final existing = parents.where((p) => p['id'] == user['id']).firstOrNull;
    parents.removeWhere((p) => p['id'] == user['id']);
    parents.add(<String, dynamic>{
      ...?existing,
      ...user,
      if (user.containsKey('avatarUrl') &&
          (user['avatarUrl'] != null || existing?['avatarUrl'] != null))
        'avatar_base64': null,
      if (!AuthService.instance.demoMode &&
          AuthService.instance.user?['id'] == user['id'])
        'serverAccount': true,
      'fullName': user['displayName'] ?? user['fullName'] ?? '',
      'username': user['username'] ?? '',
      'email': user['email'] ?? '',
      'phone': user['phone'] ?? '',
      'role':
          (user['defaultRelationship'] ?? user['relationship']) ==
              'other_guardian'
          ? 'guardian'
          : user['defaultRelationship'] ?? user['relationship'] ?? 'guardian',
      'notifications': existing?['notifications'] ?? true,
      'biometric': existing?['biometric'] ?? false,
    });
    d['parentId'] = user['id'];
    d['childId'] = selectedChildId;
  });

  Future<void> updateAuthenticatedProfile(Map<String, dynamic> user) => _write((
    d,
  ) {
    final parent = (d['parents'] as List)
        .where((p) => p['id'] == user['id'])
        .firstOrNull;
    if (parent == null) return;
    if (user.containsKey('avatarUrl') &&
        (user['avatarUrl'] != null || parent['avatarUrl'] != null)) {
      parent.remove('avatar_base64');
    }
    parent.addAll(user);
    parent['email'] = user['email'] ?? '';
    parent['phone'] = user['phone'] ?? '';
    parent['fullName'] = user['displayName'] ?? user['fullName'] ?? '';
    final role = user['defaultRelationship'] ?? user['relationship'];
    parent['role'] = role == 'other_guardian' ? 'guardian' : role ?? 'guardian';
  });

  Future<void> clearAuthenticatedCache() => _write((d) {
    // Keep offline drafts while clearing the active account and selection.
    d['parentId'] = null;
    d['childId'] = null;
  });

  Future<void> cacheAuthenticatedChildren(
    String owner,
    List<Map<String, dynamic>> profiles, {
    int? beforeProfileWrites,
    int? ownerEpoch,
    int? read,
  }) => _write((d) {
    if (d['parentId'] != owner ||
        (ownerEpoch != null && _ownerEpoch != ownerEpoch) ||
        (read != null && read < _appliedProfileRead) ||
        (beforeProfileWrites != null &&
            beforeProfileWrites != _profileWrites)) {
      return;
    }
    final cached = (d['children'] as List).cast<Map<String, dynamic>>();
    final mappings = d['serverIds'] as Map? ?? const {};
    final localIds = <String, String>{
      for (final child in cached.where((c) => c['parentId'] == owner))
        (mappings[child['id']] ?? child['id']) as String: child['id'] as String,
    };
    final visible = profiles.map((profile) => profile['id']).toSet();
    cached.removeWhere(
      (c) =>
          c['parentId'] == owner &&
          c['server'] == true &&
          !visible.contains(mappings[c['id']] ?? c['id']),
    );
    for (final profile in profiles) {
      final id = profile['id'] as String;
      _mergeServerProfile(cached, owner, localIds[id] ?? id, profile);
    }
    if (!cached.any((c) => c['parentId'] == owner && c['id'] == d['childId'])) {
      d['childId'] = null;
    }
    if (read != null) _appliedProfileRead = read;
  });

  void _mergeServerProfile(
    List<Map<String, dynamic>> cached,
    String owner,
    String localId,
    Map<String, dynamic> profile,
  ) {
    final next = GrowthApi.childFromApi(profile, owner)..['id'] = localId;
    final index = cached.indexWhere(
      (c) => c['parentId'] == owner && c['id'] == localId,
    );
    if (index == -1) {
      cached.add(next);
      return;
    }
    // Keep the local ID and feature caches, including pending diary/media writes.
    next.remove('records');
    next.remove('members');
    next.remove('pending');
    final current = cached[index];
    if (next.containsKey('avatar_url') &&
        (next['avatar_url'] != null || current['avatar_url'] != null)) {
      current.remove('avatar_base64');
    }
    current.addAll(next);
  }
  /// Chủ hồ sơ (hoặc bé tạo trên máy) có toàn quyền; người được chia sẻ chỉ có
  /// quyền theo từng mục do chủ hồ sơ cấp (F23).
  bool isChildOwner(String? childId) {
    final child = childId == null ? null : _findChild(childId);
    return child == null || child['server'] != true || child['role'] != 'member';
  }

  /// 'none' | 'view' | 'edit' của tài khoản hiện tại với một mục của bé.
  String childAccess(String? childId, String scope) {
    if (isChildOwner(childId)) return 'edit';
    final child = _findChild(childId!)!;
    final access = child['access'];
    final level = access is Map ? access[scope] : null;
    if (level is String) return level;
    // Bản cache cũ chỉ có growthAccess / teethingAccess
    return (child['${scope}Access'] as String?) ?? 'none';
  }

  bool canViewChild(String? childId, String scope) =>
      childAccess(childId, scope) != 'none';

  bool canEditChild(String? childId, String scope) =>
      childAccess(childId, scope) == 'edit';

  /// Đã đăng nhập tài khoản thật (không phải demo): chia sẻ phải đi qua máy chủ.
  bool get canShareOnServer =>
      AuthService.instance.user != null && !AuthService.instance.demoMode;

  /// Resolve the canonical server ID before sharing or starting an assessment.
  Future<String> sharingChildId(String childId) async {
    final child = childById(childId);
    if (child == null) throw StateError('Không tìm thấy hồ sơ bé');
    if (child['server'] == true) return serverChildId(childId)!;
    final owner = _profileOwner;
    if (owner != null && !demoServerIds.containsKey(childId)) {
      return _importChildProfile(owner, childId, child);
    }
    final account = await linkedAccount(childId);
    if (account == null) {
      throw StateError('Cần kết nối máy chủ để chia sẻ hồ sơ bé');
    }
    return account.childId;
  }

  /// Refresh the server profiles and their avatar references for this session.
  Future<void> refreshAuthenticatedChildProfiles() async {
    final owner = _profileOwner;
    if (owner == null) return;
    final epoch = _ownerEpoch;
    final read = ++_profileReads;
    final beforeWrites = _profileWrites;
    final response = await AuthService.instance.authorizedRequest('GET', '/children');
    if (_profileOwner != owner || _ownerEpoch != epoch) return;
    final profiles = (response['children'] as List)
        .map((c) => Map<String, dynamic>.from(c as Map))
        .toList();
    await cacheAuthenticatedChildren(
      owner,
      profiles,
      beforeProfileWrites: beforeWrites,
      ownerEpoch: epoch,
      read: read,
    );
  }

  /// Tải lại danh sách bé (của mình + được chia sẻ) sau khi nhận lời mời / rời hồ sơ.
  Future<void> reloadAuthenticatedChildren() async {
    final owner = _profileOwner;
    if (owner == null) return;
    final epoch = _ownerEpoch;
    await refreshAuthenticatedChildProfiles();
    for (final child in children) {
      if (_profileOwner != owner || _ownerEpoch != epoch) return;
      final id = child['id'] as String;
      if (child['server'] != true && !demoServerIds.containsKey(id)) {
        try {
          await _importChildProfile(owner, id, child);
        } on AuthException catch (error) {
          if (error.code == 'NETWORK_ERROR' || !AuthService.instance.signedIn) {
            break;
          }
          // A rejected older profile remains available on this device for correction.
        }
      }
    }
  }

  Future<void> selectChild(String id) async {
    final epoch = _ownerEpoch;
    if (childById(id) == null) {
      throw StateError('Hồ sơ không thuộc tài khoản hiện tại');
    }
    if (GrowthApi.instance.signedIn &&
        childById(id)?['growthAccess'] != 'none') {
      await refreshGrowth(id);
    }
    final owner = _profileOwner;
    final local = _findChild(id);
    if (owner != null &&
        local != null &&
        local['server'] != true &&
        !demoServerIds.containsKey(id)) {
      try {
        await _importChildProfile(owner, id, local);
      } on AuthException {
        if (_profileOwner != owner || _ownerEpoch != epoch) rethrow;
        // The old profile remains usable locally until it can be synced or edited.
      }
    }
    await _write((d) {
      if (_ownerEpoch != epoch || _findChild(id) == null) {
        throw AuthException('SESSION_CHANGED', {});
      }
      d['childId'] = id;
    });
  }

  Future<void> saveParent(Map<String, Object?> fields) => _write((d) {
    final p = (d['parents'] as List).firstWhere(
      (p) => p['id'] == d['parentId'],
    );
    if ((d['parents'] as List).any(
      (other) =>
          other['id'] != p['id'] &&
          other['email'].toString().toLowerCase() ==
              fields['email'].toString().toLowerCase(),
    )) {
      throw StateError('Email đã được dùng');
    }
    p.addAll(fields);
  });
  Future<void> register(Map<String, Object?> fields) => _write((d) {
    if ((d['parents'] as List).any(
      (p) =>
          p['email'].toString().toLowerCase() ==
          fields['email'].toString().toLowerCase(),
    )) {
      throw StateError('Email đã được dùng');
    }
    final id = 'parent_${DateTime.now().microsecondsSinceEpoch}';
    (d['parents'] as List).add({
      'id': id,
      ...fields,
      'notifications': true,
      'biometric': false,
    });
    d['parentId'] = id;
    d['childId'] = null;
  });
  String? get _profileOwner {
    final auth = AuthService.instance;
    final owner = auth.user?['id'] as String?;
    return !auth.demoMode && owner == _data['parentId'] ? owner : null;
  }

  static String newChildId() => _uuidV4();

  Map<String, dynamic> _profileBody(Map<String, Object?> fields) => {
    'fullName': fields['full_name'],
    'dateOfBirth': fields['date_of_birth'],
    'gender': fields['gender'],
    'gestationalWeeks': fields['gestational_weeks'],
    'birthWeightKg': fields['birth_weight_kg'],
  };

  Future<String> _importChildProfile(
    String owner,
    String localId,
    Map<String, Object?> fields,
  ) {
    final key = (owner, localId);
    return _profileImports.putIfAbsent(key, () async {
      try {
        final epoch = _ownerEpoch;
        final ids = await _serverIds([localId]);
        if (_profileOwner != owner || _ownerEpoch != epoch) {
          throw AuthException('SESSION_CHANGED', {});
        }
        final id = ids[localId]!;
        final profile = await AuthService.instance.authorizedRequest(
          'POST',
          '/children',
          body: {'id': id, ..._profileBody(fields)},
        );
        await _cacheSavedProfile(owner, epoch, localId, profile);
        return id;
      } finally {
        _profileImports.remove(key);
      }
    });
  }

  Future<void> _cacheSavedProfile(
    String owner,
    int epoch,
    String localId,
    Map<String, dynamic> profile, {
    bool select = false,
  }) => _write((d) {
    if (_profileOwner != owner || _ownerEpoch != epoch) {
      throw AuthException('SESSION_CHANGED', {});
    }
    final cached = (d['children'] as List).cast<Map<String, dynamic>>();
    _mergeServerProfile(cached, owner, localId, profile);
    _profileWrites++;
    if (select) d['childId'] = localId;
  });

  Future<String> saveChild(
    String? id,
    Map<String, Object?> fields, {
    String? creationId,
  }) async {
    if (!signedIn) throw AuthException('SESSION_EXPIRED', {});
    final owner = _profileOwner;
    if (owner != null) {
      final epoch = _ownerEpoch;
      final existing = id == null ? null : _findChild(id);
      if (id != null && (existing == null || !isChildOwner(id))) {
        throw StateError('Không có quyền sửa hồ sơ');
      }
      final values = {...?existing, ...fields};
      final localId = id ?? creationId ?? newChildId();
      Map<String, dynamic> profile;
      if (id == null) {
        profile = await AuthService.instance.authorizedRequest(
          'POST',
          '/children',
          body: {'id': localId, ..._profileBody(values)},
        );
      } else {
        final remoteId = existing!['server'] == true
            ? serverChildId(id)!
            : await _importChildProfile(owner, id, values);
        if (_profileOwner != owner || _ownerEpoch != epoch) {
          throw AuthException('SESSION_CHANGED', {});
        }
        profile = await AuthService.instance.authorizedRequest(
          'PUT',
          '/children/$remoteId',
          body: _profileBody(values),
        );
      }
      await _cacheSavedProfile(
        owner,
        epoch,
        localId,
        profile,
        select: id == null,
      );
      if (fields.containsKey('avatar_base64')) {
        try {
          final base64 = fields['avatar_base64'] as String?;
          if (_profileOwner != owner || _ownerEpoch != epoch) {
            throw AuthException('SESSION_CHANGED', {});
          }
          final remoteId = profile['id'] as String;
          final url = await AuthService.instance.saveAvatar(
            '/children/$remoteId/avatar',
            base64 == null ? null : base64Decode(base64),
          );
          await _write((d) {
            if (_profileOwner != owner || _ownerEpoch != epoch) {
              throw AuthException('SESSION_CHANGED', {});
            }
            final cached = (d['children'] as List).firstWhere(
              (c) => c['parentId'] == owner && c['id'] == localId,
            ) as Map;
            cached['avatar_url'] = url;
            cached.remove('avatar_base64');
            _profileWrites++;
          });
        } catch (error) {
          throw ChildAvatarSaveException(localId, error);
        }
      }
      return localId;
    }
    if (AuthService.instance.signedIn && !AuthService.instance.demoMode) {
      throw AuthException('SESSION_CHANGED', {});
    }
    if (parent['serverAccount'] == true) {
      throw AuthException('SESSION_EXPIRED', {});
    }
    if (id != null &&
        childById(id)?['server'] == true &&
        !GrowthApi.instance.signedIn) {
      throw GrowthApiException('SESSION_EXPIRED');
    }
    if (GrowthApi.instance.signedIn) {
      if (_data['parentId'] != GrowthApi.instance.user?['id']) {
        throw GrowthApiException('SESSION_CHANGED');
      }
      final owner = _data['parentId'];
      final result = await GrowthApi.instance.request(
        id == null ? 'POST' : 'PUT',
        id == null ? '/children' : '/children/$id',
        _profileBody(fields),
      );
      final next = GrowthApi.childFromApi(result, owner as String);
      await _write((d) {
        if (d['parentId'] != owner) return;
        final list = d['children'] as List;
        final old = list.where((c) => c['id'] == result['id']).firstOrNull;
        if (old != null) next['records'] = old['records'];
        list.removeWhere((c) => c['id'] == result['id']);
        list.add(next);
        if (id == null) d['childId'] = result['id'];
      });
      return result['id'] as String;
    }
    final childId = id ?? 'child_${DateTime.now().microsecondsSinceEpoch}';
    if (id != null && childById(id) == null) {
      throw StateError('Không có quyền sửa hồ sơ');
    }
    await _write((d) {
      final list = d['children'] as List;
      if (id == null) {
        list.add({
          'id': childId,
          'parentId': d['parentId'],
          'records': [],
          'members': [],
          'pending': [],
          ...fields,
        });
      } else {
        list.firstWhere((c) => c['id'] == id).addAll(fields);
      }
      if (id == null) d['childId'] = childId;
    });
    return childId;
  }

  List<Map<String, dynamic>> records(String id) =>
      ((_findChild(id)?['records'] ?? const []) as List)
          .map((r) => _copy(r as Map))
          .toList();

  int recordCount(String id) =>
      ((_findChild(id)?['records'] ?? const []) as List).length;

  int journalEntryCount(String childId) {
    final child = _findChild(childId);
    if (child == null) return 0;
    final saved = child['journalEntries'] as List?;
    if (saved != null) return saved.length;
    return child['journal'] is Map ? 1 : 0;
  }

  int vaccinationCount(String id) =>
      ((_findChild(id)?['vaccinations'] ?? const []) as List).length;

  int toothCount(String id) =>
      ((_findChild(id)?['teeth'] ?? const []) as List).length;
  Future<void> refreshGrowth(String id) async {
    if (!GrowthApi.instance.signedIn) return;
    final owner = _data['parentId'];
    final key = '$owner:$id';
    final revision = (_growthRevisions[key] ?? 0) + 1;
    _growthRevisions[key] = revision;
    final result = await GrowthApi.instance.request(
      'GET',
      '/children/$id/growth/tracking',
    );
    await _write((d) {
      if (d['parentId'] != owner || _growthRevisions[key] != revision) return;
      final profiles = d['children'] as List;
      final c = profiles
          .where((c) => c['id'] == id && c['parentId'] == owner)
          .firstOrNull;
      if (c == null) return;
      c.addAll({
        'records': GrowthApi.recordsFromApi(result),
        'full_name': result['child']['fullName'],
        'gender': result['child']['sex'] ?? result['child']['gender'],
        'date_of_birth': result['child']['dateOfBirth'],
        'growthAccess': result['child']['growthAccess'],
      });
    });
  }

  Future<void> deleteMeasurement(String childId, String measurementId) async {
    if (!canEditChild(childId, 'growth')) throw StateError('Bạn chỉ có quyền xem mục này');
    await GrowthApi.instance.request(
      'DELETE',
      '/children/$childId/growth/measurements/$measurementId',
    );
    await refreshGrowth(childId);
  }

  Future<void> addRecord(String id, Map<String, dynamic> record) async {
    if (childById(id) == null) throw StateError('Không có quyền sửa số đo');
    if (!canEditChild(id, 'growth')) throw StateError('Bạn chỉ có quyền xem mục này');
    if (childById(id)?['server'] == true && !GrowthApi.instance.signedIn) {
      throw GrowthApiException('SESSION_EXPIRED');
    }
    if (GrowthApi.instance.signedIn) {
      if (childById(id)?['server'] != true ||
          _data['parentId'] != GrowthApi.instance.user?['id']) {
        throw GrowthApiException('SESSION_CHANGED');
      }
      await GrowthApi.instance.request(
        'PUT',
        '/children/$id/growth/days/${record['date'].toString().substring(0, 10)}',
        GrowthApi.dayPayload(record),
      );
      await refreshGrowth(id);
      return;
    }
    await _write((d) {
      final c = (d['children'] as List).firstWhere((c) => c['id'] == id);
      (c['records'] as List).add({
        ...record,
        '_sequence': (c['records'] as List).length + 1,
      });
      (c['records'] as List).sort((a, b) {
        final dateOrder = a['date'].toString().compareTo(b['date'].toString());
        return dateOrder != 0
            ? dateOrder
            : ((a['_sequence'] ?? 0) as int).compareTo(
                (b['_sequence'] ?? 0) as int,
              );
      });
    });
  }

  List<Map<String, dynamic>> journalEntries(String childId) {
    final child = _findChild(childId);
    if (child == null) return [];
    final saved = child['journalEntries'] as List?;
    final legacy = child['journal'] as Map?;
    final entries = saved != null
        ? saved.map((e) => _copy(e as Map)).toList()
        : legacy == null
        ? <Map<String, dynamic>>[]
        : [
            {
              ..._copy(legacy),
              'id': 'legacy_$childId',
              'note': legacy['title'] ?? '',
              'mood': 'Vui vẻ',
              'domains': <String>[],
            },
          ];
    entries.sort(
      (a, b) => b['date'].toString().compareTo(a['date'].toString()),
    );
    return entries;
  }

  static List<Map<String, dynamic>> _mediaOf(Map? entry) => [
    for (final m in (entry?['media'] as List? ?? const []))
      Map<String, dynamic>.from(m as Map),
  ];

  /// Photo / video still to be uploaded from this device.
  static bool _mediaPending(Map m) =>
      m['uploaded'] != true && m['rejected'] == null && m['path'] != null;

  /// Id for a new journal photo / video (diary_media.id on the backend).
  static String newMediaId() => _uuidV4();

  Future<void> _removeFiles(Iterable<Map> media) async {
    for (final m in media) {
      if (m['path'] != null) {
        await JournalMediaFiles.instance.remove(m['path'] as String);
      }
    }
  }

  /// Saved on this device first (works offline), then sent to the backend in
  /// the background: the entry, then its photos / videos (`media` items with a
  /// local `path`). Until the backend confirms them the entry keeps
  /// `pendingSync` / the items `uploaded: false`, and [syncJournal] sends them again.
  Future<void> saveJournalEntry(
    String childId,
    Map<String, dynamic> entry,
  ) async {
    if (childById(childId) == null) {
      throw StateError('Không có quyền sửa nhật ký');
    }
    if (!canEditChild(childId, 'diary')) throw StateError('Bạn chỉ có quyền xem mục này');
    final before = journalEntries(childId)
        .where((e) => e['id'] == entry['id'])
        .firstOrNull;
    final value = {
      ...entry,
      'childId': childId,
      'pendingSync': '${DateTime.now().microsecondsSinceEpoch}',
    };
    await _writeJournal(childId, (entries, _) {
      final index = entries.indexWhere((e) => e['id'] == entry['id']);
      index < 0 ? entries.add(value) : entries[index] = value;
    });
    final kept = {for (final m in _mediaOf(value)) m['id']};
    await _removeFiles(_mediaOf(before).where((m) => !kept.contains(m['id'])));
    unawaited(_pushJournal(childId));
  }

  Future<void> deleteJournalEntry(String childId, String entryId) async {
    if (childById(childId) == null) {
      throw StateError('Không có quyền sửa nhật ký');
    }
    if (!canEditChild(childId, 'diary')) throw StateError('Bạn chỉ có quyền xem mục này');
    final before = journalEntries(childId)
        .where((e) => e['id'] == entryId)
        .firstOrNull;
    await _writeJournal(childId, (entries, deleted) {
      entries.removeWhere((e) => e['id'] == entryId);
      deleted.add(entryId);
    });
    await _removeFiles(_mediaOf(before));
    unawaited(_pushJournal(childId));
  }

  /// Edits the journal of [childId] in one write: entries plus ids deleted on
  /// this device that the backend has not confirmed yet (`journalDeleted`).
  Future<void> _writeJournal(
    String childId,
    void Function(List<Map<String, dynamic>> entries, Set<String> deleted)
    change,
  ) {
    final entries = journalEntries(childId);
    return _write((d) {
      final c = (d['children'] as List).firstWhere((c) => c['id'] == childId);
      final saved = c['journalEntries'] as List?;
      // Đọc lại trong lượt ghi để không đè thay đổi vừa xếp hàng trước
      final current = saved == null
          ? entries
          : [for (final e in saved) _copy(e as Map)];
      final deleted = Set<String>.from(c['journalDeleted'] as List? ?? []);
      change(current, deleted);
      current.sort(
        (a, b) => b['date'].toString().compareTo(a['date'].toString()),
      );
      c['journalEntries'] = current;
      c['journalDeleted'] = deleted.toList();
      c['journal'] = current.isEmpty
          ? null
          : {
              ...current.first,
              'title': current.first['note'],
              'category':
                  (current.first['domains'] as List?)?.join(' · ') ?? 'Nhật ký',
            };
    });
  }

  final _journalPushes = <String, Future<bool>>{};

  /// Sends pending saves / deletes / files of [childId]; one run per child at
  /// a time. False when offline or not linked (pending items are kept).
  Future<bool> _pushJournal(String childId) =>
      _journalPushes[childId] ??= _pushJournalNow(childId).whenComplete(() {
        // Không trả về Future đã xóa: whenComplete sẽ chờ chính nó
        _journalPushes.remove(childId);
      });

  Future<bool> _pushJournalNow(String childId) async {
    final remote = journalRemote;
    if (remote == null) return false;
    try {
      final account = await linkedAccount(childId);
      if (account == null) return false;
      // Mỗi bản (id + token) / mỗi file gửi 1 lần / lượt; bản sửa trong lúc
      // gửi được gửi tiếp
      final triedSaves = <String>{}, triedUploads = <String>{};
      String saveKey(Map e) => '${e['id']}@${e['pendingSync']}';
      while (true) {
        final child = childById(childId);
        if (child == null) return false;
        final deletes = [
          for (final id in (child['journalDeleted'] as List? ?? []))
            if (triedSaves.add('delete:$id')) id as String,
        ];
        final work = journalEntries(childId).where((e) {
          final save =
              e['pendingSync'] != null && !triedSaves.contains(saveKey(e));
          return save ||
              _mediaOf(
                e,
              ).any((m) => _mediaPending(m) && !triedUploads.contains(m['id']));
        }).toList();
        if (deletes.isEmpty && work.isEmpty) return true;
        for (final id in deletes) {
          await remote.remove(account, id);
          await _writeJournal(childId, (_, deleted) => deleted.remove(id));
        }
        for (final entry in work) {
          final token = entry['pendingSync'];
          if (token != null && triedSaves.add(saveKey(entry))) {
            bool sameVersion(Map<String, dynamic> e) =>
                e['id'] == entry['id'] && e['pendingSync'] == token;
            try {
              await remote.save(account, entry);
            } on ApiException catch (e) {
              // 410: đã xóa ở máy khác → bỏ trên máy này
              if (e.statusCode == 410) {
                await _writeJournal(
                  childId,
                  (entries, _) => entries.removeWhere(sameVersion),
                );
                await _removeFiles(_mediaOf(entry));
              }
              // Dữ liệu bị từ chối: giữ trên máy, lần đồng bộ sau gửi lại
              if (!e.rejected) rethrow;
              continue;
            }
            await _writeJournal(childId, (entries, _) {
              for (final e in entries.where(sameVersion)) {
                e.remove('pendingSync');
              }
            });
          }
          for (final media in _mediaOf(entry).where(_mediaPending)) {
            if (triedUploads.add(media['id'] as String)) {
              await _uploadJournalMedia(
                remote,
                account,
                childId,
                entry['id'] as String,
                media,
              );
            }
          }
        }
      }
    } catch (_) {
      return false;
    }
  }

  Future<void> _uploadJournalMedia(
    JournalRemote remote,
    VaccinationAccount account,
    String childId,
    String entryId,
    Map<String, dynamic> media,
  ) async {
    String? rejected;
    if (!await JournalMediaFiles.instance.exists(media['path'] as String)) {
      rejected = 'Không còn file trên máy';
    } else {
      try {
        await remote.uploadMedia(account, entryId, media);
      } on ApiException catch (e) {
        if (!e.rejected) rethrow;
        // Quá lớn / sai loại file: gửi lại cũng vậy. Lỗi 4xx khác thử lại sau.
        if (e.statusCode != 413 && e.statusCode != 415) return;
        rejected = e.message;
      }
    }
    await _writeJournal(childId, (entries, _) {
      for (final e in entries.where((e) => e['id'] == entryId)) {
        // Gửi lại nhật ký để backend bỏ file bị từ chối khỏi danh sách
        if (rejected != null) e['pendingSync'] = 'rejected-${media['id']}';
        e['media'] = [
          for (final m in _mediaOf(e))
            m['id'] == media['id']
                ? {
                    ...m,
                    if (rejected == null)
                      'uploaded': true
                    else
                      'rejected': rejected,
                  }
                : m,
        ];
      }
    });
  }

  /// Ảnh lưu base64 trong nhật ký (trước khi có MinIO) → file + media item.
  Future<void> _convertLegacyPhotos(String childId) async {
    for (final e in journalEntries(childId).where((e) => e['photo'] != null)) {
      final id = newMediaId();
      final String path;
      try {
        path = await JournalMediaFiles.instance.keepBytes(
          base64Decode(e['photo'] as String),
          id,
          '.jpg',
        );
      } catch (_) {
        continue;
      }
      await _writeJournal(childId, (entries, _) {
        for (final x in entries.where(
          (x) => x['id'] == e['id'] && x['photo'] == e['photo'],
        )) {
          x
            ..remove('photo')
            ..['media'] = [
              ..._mediaOf(x),
              {'id': id, 'type': 'image', 'path': path, 'uploaded': false},
            ]
            ..['pendingSync'] = 'photo-$id';
        }
      });
    }
  }

  /// Sends what is saved only on this device, then replaces the cached diary
  /// with the backend copy (entries still pending stay as on this device;
  /// local copies of uploaded files are kept for offline viewing).
  ///
  /// The first sync of a child on this device uploads every local entry
  /// (written before the diary was stored on the backend). Returns false when
  /// offline (the cache is kept).
  Future<bool> syncJournal(String childId) async {
    final remote = journalRemote;
    if (remote == null || childById(childId) == null) return false;
    final parentId = _data['parentId'];
    if (!((_data['journalSynced'] as List?) ?? const []).contains(childId)) {
      await _writeJournal(childId, (entries, _) {
        for (final e in entries) {
          e['pendingSync'] ??= 'first-sync';
        }
      });
    }
    await _convertLegacyPhotos(childId);
    final List<Map<String, dynamic>> server;
    try {
      if (canEditChild(childId, 'diary') && !await _pushJournal(childId)) {
        return false;
      }
      final account = await linkedAccount(childId);
      if (account == null) return false;
      server = await remote.fetch(account);
    } catch (_) {
      return false;
    }
    if (_data['parentId'] != parentId || childById(childId) == null) {
      return false;
    }
    final dropped = <Map>[];
    await _writeJournal(childId, (entries, deleted) {
      final local = {for (final e in entries) e['id']: e};
      final pending = entries.where((e) => e['pendingSync'] != null).toList();
      final pendingIds = {for (final e in pending) e['id']};
      final merged = [
        for (final e in server)
          if (!pendingIds.contains(e['id']) && !deleted.contains(e['id']))
            {
              ...e,
              'childId': childId,
              'media': _mergeMedia(_mediaOf(local[e['id']]), _mediaOf(e)),
            },
        ...pending,
      ];
      final keptIds = {
        for (final e in merged)
          for (final m in _mediaOf(e)) m['id'],
      };
      for (final e in entries) {
        dropped.addAll(_mediaOf(e).where((m) => !keptIds.contains(m['id'])));
      }
      entries
        ..clear()
        ..addAll(merged);
    });
    await _removeFiles(dropped);
    await _write((d) {
      final synced = Set<String>.from(d['journalSynced'] as List? ?? []);
      d['journalSynced'] = (synced..add(childId)).toList();
    });
    return true;
  }

  /// Backend files (with local `path` when this device has a copy) plus
  /// local files not uploaded yet.
  static List<Map<String, dynamic>> _mergeMedia(
    List<Map<String, dynamic>> local,
    List<Map<String, dynamic>> server,
  ) {
    final paths = {for (final m in local) m['id']: m['path']};
    final serverIds = {for (final m in server) m['id']};
    return [
      for (final m in server) {...m, 'path': ?paths[m['id']]},
      ...local.where(
        (m) =>
            !serverIds.contains(m['id']) &&
            (_mediaPending(m) || m['rejected'] != null),
      ),
    ];
  }

  final _mediaUrls = <String, (String, DateTime)>{};

  /// Download link for a photo / video not on this device (renewed before it
  /// expires). Null when offline.
  Future<String?> journalMediaUrl(
    String childId,
    String entryId,
    Map media,
  ) async {
    bool fresh(DateTime? t) =>
        t != null && t.isAfter(DateTime.now().add(const Duration(minutes: 1)));
    final id = media['id'] as String;
    final cached = _mediaUrls[id];
    if (cached != null && fresh(cached.$2)) return cached.$1;
    if (media['url'] != null &&
        fresh(DateTime.tryParse(media['expiresAt'] as String? ?? ''))) {
      return media['url'] as String;
    }
    final remote = journalRemote;
    if (remote == null) return null;
    try {
      final account = await linkedAccount(childId);
      if (account == null) return null;
      final link = await remote.mediaUrl(account, entryId, id);
      _mediaUrls[id] = link;
      return link.$1;
    } catch (_) {
      return null;
    }
  }

  Set<String> completedActivities(String childId) => {
    for (final id in _activityMarks(_findChild(childId), 'completedActivities'))
      if (canEditChild(childId, 'activities') || id == activityDisplayId(id))
        activityDisplayId(id),
  };

  Set<String> get favoriteActivities => {
    for (final id in _activityMarks(
      _parents.where((p) => p['id'] == _data['parentId']).firstOrNull,
      'favoriteActivities',
    ))
      activityDisplayId(id),
  };

  Set<String> _activityMarks(Map? row, String field) =>
      Set<String>.from(row?[field] as List? ?? const []);

  Future<void>? _activityQueue;
  Future<T> _queueActivity<T>(Future<T> Function() action) {
    final previous = _activityQueue;
    final result = (() async {
      await previous;
      return action();
    })();
    _activityQueue = result.then<void>((_) {}, onError: (Object _, StackTrace _) {});
    return result;
  }

  void _checkActivitySession(String owner, int epoch) {
    if (_data['parentId'] != owner || _ownerEpoch != epoch) {
      throw AuthException('SESSION_CHANGED', {});
    }
    if (parent['serverAccount'] == true && _profileOwner != owner) {
      throw AuthException('SESSION_EXPIRED', {});
    }
  }

  Map _activityRow(Map data, String owner, String? childId) {
    final row = childId == null
        ? (data['parents'] as List).cast<Map>().firstWhere((p) => p['id'] == owner)
        : (data['children'] as List).cast<Map>().where(
            (c) => c['id'] == childId && c['parentId'] == owner,
          ).firstOrNull;
    if (row == null) throw StateError('Hồ sơ không thuộc tài khoản hiện tại');
    return row;
  }

  Future<void> setActivityDone(String childId, String activityId, bool done) =>
      _saveActivityMark(childId, activityId, done);

  Future<void> setActivityFavorite(String activityId, bool favorite) =>
      _saveActivityMark(null, activityId, favorite);

  Future<void> _saveActivityMark(String? childId, String id, bool value) {
    final owner = _data['parentId'] as String?;
    if (owner == null) return Future.error(StateError('Vui lòng đăng nhập'));
    final epoch = _ownerEpoch;
    return _queueActivity(() async {
      _checkActivitySession(owner, epoch);
      _activityRow(_data, owner, childId);
      if (childId != null && !canEditChild(childId, 'activities')) {
        throw StateError('Bạn chỉ có quyền xem mục này');
      }
      if (!activityCatalog.any((activity) => activity.id == id) &&
          !bundledActivityCatalog.any((activity) => activity.id == id)) {
        throw ArgumentError('Hoạt động không tồn tại');
      }
      final remote = activityRemote;
      final canonical = bundledActivityAliases[id] ?? id;
      final synced = remote != null && _uuid.hasMatch(canonical);
      if (remote != null && synced) {
        if (childId == null) {
          final userId = (await _serverIds([owner]))[owner]!;
          _checkActivitySession(owner, epoch);
          await remote.setFavorite(userId, canonical, value);
        } else {
          final account = await linkedAccount(childId);
          _checkActivitySession(owner, epoch);
          if (account == null) throw StateError('Hồ sơ chưa đồng bộ');
          await remote.setDone(account, canonical, value);
        }
      }
      final field = childId == null ? 'favoriteActivities' : 'completedActivities';
      await _write((data) {
        _checkActivitySession(owner, epoch);
        final row = _activityRow(data, owner, childId);
        final marks = _activityMarks(row, field)
          ..removeWhere((mark) => (bundledActivityAliases[mark] ?? mark) == canonical);
        if (value) marks.add(synced ? canonical : id);
        row[field] = marks.toList();
      });
    });
  }

  Future<bool> syncActivities(String childId) {
    final owner = _data['parentId'] as String?;
    final remote = activityRemote;
    if (owner == null || remote == null) return Future.value(false);
    final epoch = _ownerEpoch;
    return _queueActivity(() async {
      var favoritesSynced = false;
      var progressSynced = false;
      try {
        _checkActivitySession(owner, epoch);
        final userId = (await _serverIds([owner]))[owner]!;
        _checkActivitySession(owner, epoch);
        await _syncActivityMarks(
          owner, epoch, null,
          fetch: () => remote.fetchFavorites(userId),
          importMark: (id) => remote.setFavorite(userId, id, true, legacyImport: true),
          canImport: true,
        );
        favoritesSynced = true;
      } catch (_) {
        // Keep cached favorites and try again on the next refresh.
      }
      try {
        _checkActivitySession(owner, epoch);
        if (childById(childId) != null && canViewChild(childId, 'activities')) {
          final account = await linkedAccount(childId);
          _checkActivitySession(owner, epoch);
          if (account != null) {
            await _syncActivityMarks(
              owner, epoch, childId,
              fetch: () => remote.fetchDone(account),
              importMark: (id) => remote.setDone(account, id, true, legacyImport: true),
              canImport: canEditChild(childId, 'activities'),
            );
            progressSynced = true;
          }
        }
      } catch (_) {
        // Keep cached progress and try again on the next refresh.
      }
      return favoritesSynced && (progressSynced || !canViewChild(childId, 'activities'));
    });
  }

  Future<void> _syncActivityMarks(
    String owner,
    int epoch,
    String? childId, {
    required Future<Set<String>> Function() fetch,
    required Future<void> Function(String) importMark,
    required bool canImport,
  }) async {
    final field = childId == null ? 'favoriteActivities' : 'completedActivities';
    final key = childId == null ? 'parent:$owner' : 'child:$owner:$childId';
    final synced = Set<String>.from(_data['activitySynced'] as List? ?? []);
    final firstSync = !synced.contains(key) &&
        (childId == null || !synced.contains('child:$childId'));
    final published = {for (final a in activityCatalog) if (a.remote) a.id};
    final original = _activityMarks(_activityRow(_data, owner, childId), field);
    var server = await fetch();
    final imported = <String>{};
    if (canImport) {
      final sent = <String>{};
      for (final id in original) {
        final mapped = bundledActivityAliases[id];
        final target = mapped ?? (firstSync && _uuid.hasMatch(id) ? id : null);
        if (target == null || !published.contains(target)) continue;
        if (!server.contains(target) && sent.add(target)) {
          _checkActivitySession(owner, epoch);
          await importMark(target);
        }
        imported.add(id);
      }
      if (sent.isNotEmpty) {
        _checkActivitySession(owner, epoch);
        server = await fetch();
      }
    }

    // A failed or unavailable catalog must not discard unsent old marks.
    final unresolved = {
      if (firstSync && canImport)
        for (final id in original)
          if (_uuid.hasMatch(id) && !imported.contains(id) && !server.contains(id)) id,
    };
    await _write((data) {
      _checkActivitySession(owner, epoch);
      final row = _activityRow(data, owner, childId);
      row[field] = {
        ...original.where((id) => !_uuid.hasMatch(id) && !imported.contains(id)),
        ...unresolved,
        ...server,
      }.toList();
      if (unresolved.isEmpty && canImport) {
        data['activitySynced'] = {
          ...?(data['activitySynced'] as List?)?.cast<String>(),
          key,
        }.toList();
      }
    });
  }

  Map<String, DateTime> teeth(String id) => {
    for (final r in (_findChild(id)?['teeth'] ?? []) as List)
      r['toothId'] as String: DateTime.parse(r['date'] as String),
  };

  String toothNote(String id, String? toothId) {
    for (final record in (_findChild(id)?['teeth'] ?? []) as List) {
      if (record['toothId'] == toothId) return record['note'] as String? ?? '';
    }
    return '';
  }

  List<Map<String, dynamic>> vaccinations(String id) =>
      ((_findChild(id)?['vaccinations'] ?? const []) as List)
          .map((r) => sanitizeVaccinationEntry(_copy(r as Map)))
          .toList();

  Future<void> saveVaccination(String id, Map<String, dynamic> record) {
    return saveVaccinations(id, [record]);
  }

  Future<void> saveVaccinations(String id, List<Map<String, dynamic>> records) {
    final child = childById(id);
    if (child == null) throw StateError('Không có quyền sửa hồ sơ');
    if (!canEditChild(id, 'vaccination')) {
      throw StateError('Bạn chỉ có quyền xem mục này');
    }
    final dob = DateTime.parse(child['date_of_birth'] as String);
    final now = DateTime.now();
    final ids = <String>{};
    for (final record in records) {
      if (!ids.add(record['id'] as String)) {
        throw ArgumentError('Mũi tiêm bị trùng');
      }
      final date = DateTime.parse(record['date'] as String);
      if (date.isBefore(DateTime(dob.year, dob.month, dob.day)) ||
          (record['given'] == true &&
              date.isAfter(DateTime(now.year, now.month, now.day)))) {
        throw ArgumentError('Ngày tiêm không hợp lệ');
      }
    }
    return _pushVaccinations(
      id,
      (remote, account) => remote.save(account, records),
    ).then(
      (_) => _write((d) {
        final c = (d['children'] as List).firstWhere((c) => c['id'] == id);
        final list = c.putIfAbsent('vaccinations', () => <dynamic>[]) as List;
        list.removeWhere((r) => ids.contains(r['id']));
        list.addAll(records.map((record) => Map<String, dynamic>.from(record)));
      }),
    );
  }

  Future<void> removeVaccination(String id, String doseId) {
    if (childById(id) == null) throw StateError('Không có quyền sửa hồ sơ');
    if (!canEditChild(id, 'vaccination')) {
      throw StateError('Bạn chỉ có quyền xem mục này');
    }
    return _pushVaccinations(
      id,
      (remote, account) => remote.remove(account, doseId),
    ).then(
      (_) => _write((d) {
        final c = (d['children'] as List).firstWhere((c) => c['id'] == id);
        (c['vaccinations'] as List?)?.removeWhere((r) => r['id'] == doseId);
      }),
    );
  }

  /// {vaccine code: followed?} — only vaccines whose default the parent changed.
  Map<String, bool> vaccinePlans(String id) => {
    for (final e in ((_findChild(id)?['vaccinePlans'] ?? const {}) as Map).entries)
      e.key as String: e.value as bool,
  };

  /// `null` resets a vaccine to its default.
  Future<void> saveVaccinePlans(String id, Map<String, bool?> plans) {
    if (childById(id) == null) throw StateError('Không có quyền sửa hồ sơ');
    if (!canEditChild(id, 'vaccination')) {
      throw StateError('Bạn chỉ có quyền xem mục này');
    }
    return _pushVaccinations(
      id,
      (remote, account) => remote.savePlans(account, plans),
    ).then(
      (_) => _write((d) {
        final c = (d['children'] as List).firstWhere((c) => c['id'] == id);
        final saved = Map<String, dynamic>.from(
          c['vaccinePlans'] as Map? ?? {},
        );
        plans.forEach(
          (code, value) =>
              value == null ? saved.remove(code) : saved[code] = value,
        );
        c['vaccinePlans'] = saved;
      }),
    );
  }

  /// Existing server identity only; never registers or creates a profile.
  /// Resolve within the active owner's cache so another account cannot reuse it.
  String? serverChildId(String childId) {
    if (_findChild(childId) == null) return null;
    if (_uuid.hasMatch(childId)) return childId;
    return demoServerIds[childId] ??
        (_data['serverIds'] as Map?)?[childId] as String?;
  }

  /// Backend uuids for local parent / child ids: ids that already are backend
  /// uuids (server-authenticated user), the seeded demo ids, else a uuid
  /// generated once on this device (registered via VaccinationRemote.link).
  Future<Map<String, String>> _serverIds(List<String> localIds) async {
    String? known(String id) => _uuid.hasMatch(id)
        ? id
        : demoServerIds[id] ?? (_data['serverIds'] as Map?)?[id] as String?;
    if (localIds.any((id) => known(id) == null)) {
      await _write((d) {
        final saved = Map<String, dynamic>.from(d['serverIds'] as Map? ?? {});
        for (final id in localIds) {
          if (known(id) == null) saved[id] ??= _uuidV4();
        }
        d['serverIds'] = saved;
      });
    }
    return {for (final id in localIds) id: known(id)!};
  }

  static final _uuid = RegExp(
    r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$',
    caseSensitive: false,
  );

  static String _uuidV4() {
    final random = Random.secure();
    final b = List<int>.generate(16, (_) => random.nextInt(256));
    b[6] = (b[6] & 0x0f) | 0x40;
    b[8] = (b[8] & 0x3f) | 0x80;
    final hex = b.map((x) => x.toRadixString(16).padLeft(2, '0')).join();
    return '${hex.substring(0, 8)}-${hex.substring(8, 12)}-'
        '${hex.substring(12, 16)}-${hex.substring(16, 20)}-${hex.substring(20)}';
  }

  Future<VaccinationAccount?> _account(String childId) async {
    final parentId = _data['parentId'] as String?;
    final child = childById(childId);
    if (parentId == null || child == null) return null;
    final ids = await _serverIds([parentId, childId]);
    return VaccinationAccount(
      userId: ids[parentId]!,
      childId: ids[childId]!,
      parent: parent,
      child: child,
    );
  }

  /// Backend identity for an accessible child. The remote can register a local
  /// profile when its development linking mode is enabled.
  Future<VaccinationAccount?> linkedAccount(String childId) async {
    final owner = _profileOwner;
    final child = _findChild(childId);
    if (owner != null && child != null && child['server'] != true &&
        !demoServerIds.containsKey(childId)) {
      await _importChildProfile(owner, childId, child);
    }
    final account = await _account(childId);
    if (account == null) return null;
    // Bé người khác chia sẻ đã có trên máy chủ và thuộc chủ hồ sơ: không đăng ký
    // lại dưới tài khoản này (máy chủ từ chối 403), quyền do chia sẻ quyết định.
    if (childById(childId)?['server'] == true || !isChildOwner(childId)) {
      return account;
    }
    final remote = vaccinationRemote;
    if (remote == null) return null;
    await remote.link(account);
    return account;
  }

  /// Fetches the latest AI comment for a journal entry and caches it in the
  /// entry (`insight`). Null when the entry has no AI request or offline-only.
  Future<VideoInsight?> refreshJournalInsight(
    String childId,
    String entryId,
  ) async {
    final remote = videoInsightRemote;
    final entry = journalEntries(childId)
        .where((e) => e['id'] == entryId)
        .firstOrNull;
    final saved = entry?['insight'] as Map?;
    if (remote == null || entry == null || saved == null) return null;
    final account = await linkedAccount(childId);
    if (account == null) return null;
    final insight = await remote.fetch(account, saved['id'] as String);
    if (jsonEncode(saved) == jsonEncode(insight.toJson())) return insight;
    return _cacheJournalInsight(childId, entryId, VideoInsight.fromJson(Map<String, dynamic>.from(saved)), insight);
  }

  final _journalInsightRetries = <(String, String)>{};

  Future<VideoInsight?> _cacheJournalInsight(
    String childId, String entryId, VideoInsight expected, VideoInsight latest,
  ) async {
    if (!canEditChild(childId, 'diary')) return latest;
    VideoInsight? result;
    var changed = false;
    await _writeJournal(childId, (entries, _) {
      final entry = entries.where((item) => item['id'] == entryId).firstOrNull;
      final saved = entry?['insight'] as Map?;
      if (entry == null || saved == null) return;
      final current = VideoInsight.fromJson(Map<String, dynamic>.from(saved));
      result = current;
      if (current.id != expected.id || current.createdAt != expected.createdAt ||
          current.status != expected.status || current.finishedAt != expected.finishedAt) return;
      result = latest;
      final value = latest.toJson();
      if (jsonEncode(saved) == jsonEncode(value)) return;
      entry['insight'] = value;
      entry['pendingSync'] = _uuidV4();
      changed = true;
    });
    if (changed) unawaited(_pushJournal(childId));
    return result;
  }

  Future<VideoInsight> retryJournalInsight(String childId, String entryId) async {
    final remote = videoInsightRemote;
    final entry = journalEntries(childId).where((e) => e['id'] == entryId).firstOrNull;
    final saved = entry?['insight'] as Map?;
    final media = _mediaOf(entry).where((m) => m['type'] == 'video').firstOrNull;
    if (!canEditChild(childId, 'diary') || saved == null || media == null || remote == null) {
      throw ApiException(409, 'Chưa có video nhật ký để thử phân tích lại');
    }
    final previous = VideoInsight.fromJson(Map<String, dynamic>.from(saved));
    if (!previous.retryable || previous.finishedAt == null) {
      throw ApiException(409, 'Video này chưa thể thử phân tích lại');
    }
    final key = (childId, entryId);
    if (!_journalInsightRetries.add(key)) {
      throw ApiException(409, 'Đang gửi lại video cho AI');
    }
    try {
      final account = await linkedAccount(childId);
      if (account == null) throw ApiException(0, 'Cần kết nối máy chủ để thử lại');
      final (bytes, filename) = await _journalRetryVideo(account, entryId, media);
      final latest = await remote.retry(account, previous, video: bytes, filename: filename);
      return await _cacheJournalInsight(childId, entryId, previous, latest) ?? latest;
    } finally {
      _journalInsightRetries.remove(key);
    }
  }

  Future<(List<int>, String)> _journalRetryVideo(
    VaccinationAccount account, String entryId, Map<String, dynamic> media,
  ) async {
    final path = media['path'] as String?;
    final files = JournalMediaFiles.instance;
    if (path != null && await files.exists(path)) {
      return (await files.read(path), Uri.file(path, windows: path.contains('\\')).pathSegments.last);
    }
    final remote = journalRemote;
    if (remote == null || media['uploaded'] != true) {
      throw ApiException(404, 'Không tìm thấy bản video đã lưu trong Nhật ký');
    }
    final (url, _) = await remote.mediaUrl(account, entryId, media['id'] as String);
    final uri = Uri.parse(url);
    final response = await http.get(uri).timeout(const Duration(minutes: 3));
    if (response.statusCode != 200 || response.bodyBytes.isEmpty) {
      throw ApiException(response.statusCode, 'Chưa tải được video đã lưu trong Nhật ký');
    }
    return (response.bodyBytes, uri.pathSegments.lastOrNull ?? 'video.mp4');
  }

  /// Journal entries with an AI comment request (`insight`), in diary order.
  List<Map<String, dynamic>> analysedJournalEntries(String childId) =>
      journalEntries(childId).where((e) => e['insight'] != null).toList();

  Future<(ProgressReviewRemote, VaccinationAccount)> _reviewAccount(
    String childId,
  ) async {
    final remote = progressReviewRemote;
    final account = remote == null ? null : await linkedAccount(childId);
    if (remote == null || account == null) {
      throw ApiException(0, 'Cần kết nối máy chủ để đánh giá tổng hợp');
    }
    return (remote, account);
  }

  /// AI summary of the analysed videos [insightIds] of [childId].
  Future<ProgressReview> createProgressReview(
    String childId,
    List<String> insightIds,
  ) async {
    if (!canEditChild(childId, 'diary')) throw StateError('Bạn chỉ có quyền xem mục này');
    final (remote, account) = await _reviewAccount(childId);
    return remote.create(account, insightIds);
  }

  /// Earlier progress reviews, newest first.
  Future<List<ProgressReview>> progressReviews(
    String childId, {
    String? activityRef,
  }) async {
    final (remote, account) = await _reviewAccount(childId);
    return remote.list(account, activityRef: activityRef);
  }

  /// Saves to the backend first, so a failed request leaves the local book unchanged.
  Future<void> _pushVaccinations(
    String childId,
    Future<void> Function(VaccinationRemote remote, VaccinationAccount account)
    push,
  ) async {
    final remote = vaccinationRemote;
    if (remote == null) return;
    final account = await _account(childId);
    if (account == null) return;
    if (isChildOwner(childId)) await remote.link(account);
    await push(remote, account);
  }

  /// Replaces the cached vaccination book and plans with the backend copy.
  ///
  /// The first sync of a child on this device uploads what was saved only
  /// locally (before the backend was reachable). Records the backend rejects
  /// stay on the device (`localOnly`). Returns false when offline (the cache is kept).
  Future<bool> syncVaccinations(String childId) async {
    final remote = vaccinationRemote;
    if (remote == null) return false;
    final account = await _account(childId);
    if (account == null) return false;
    final parentId = _data['parentId'];
    final firstSync = !((_data['vaccinationSynced'] as List?) ?? const [])
        .contains(childId);
    final kept = <Map<String, dynamic>>[];
    List<Map<String, dynamic>> records;
    Map<String, bool> plans;
    try {
      if (isChildOwner(childId)) await remote.link(account);
      (records, plans) = await (
        remote.fetch(account),
        remote.fetchPlans(account),
      ).wait;
      if (firstSync && canEditChild(childId, 'vaccination')) {
        final onServer = {for (final r in records) r['id']};
        final localOnly = vaccinations(childId)
            .where((r) => !onServer.contains(r['id']))
            .toList();
        for (final record in localOnly) {
          try {
            await remote.save(account, [record]);
          } on ApiException catch (e) {
            if (!e.rejected) rethrow;
            kept.add({...record, 'localOnly': true});
          }
        }
        final localPlans = {
          for (final e in vaccinePlans(childId).entries)
            if (!plans.containsKey(e.key)) e.key: e.value,
        };
        if (localPlans.isNotEmpty) await remote.savePlans(account, localPlans);
        if (localOnly.isNotEmpty || localPlans.isNotEmpty) {
          (records, plans) = await (
            remote.fetch(account),
            remote.fetchPlans(account),
          ).wait;
        }
      }
    } catch (_) {
      return false;
    }
    if (_data['parentId'] != parentId || childById(childId) == null) {
      return false;
    }
    await _write((d) {
      final c = (d['children'] as List).firstWhere((c) => c['id'] == childId);
      final stayLocal = [
        ...(c['vaccinations'] as List? ?? const []).where(
          (r) => r['localOnly'] == true,
        ),
        ...kept,
      ];
      final serverIds = {for (final r in records) r['id']};
      c['vaccinations'] = [
        for (final r in records) sanitizeVaccinationEntry(r),
        for (final r in stayLocal)
          if (!serverIds.contains(r['id']))
            sanitizeVaccinationEntry(Map<String, dynamic>.from(r as Map)),
      ];
      c['vaccinePlans'] = plans;
      final synced = Set<String>.from(d['vaccinationSynced'] as List? ?? []);
      d['vaccinationSynced'] = (synced..add(childId)).toList();
    });
    return true;
  }

  Future<void> saveTooth(
    String id,
    String toothId,
    DateTime date, {
    String? note,
  }) async {
    final owner = _data['parentId'];
    final epoch = _ownerEpoch;
    final savedNote = (note ?? toothNote(id, toothId)).trim();
    if (savedNote.runes.length > 1000) {
      throw ArgumentError('Ghi chú tối đa 1000 ký tự');
    }
    final child = childById(id);
    if (child == null) throw StateError('Không có quyền sửa hồ sơ');
    _teething.requireEdit(id);
    final day = DateTime(date.year, date.month, date.day);
    final now = DateTime.now();
    final dob = DateTime.parse(child['date_of_birth'] as String);
    if (!PrimaryTooth.all.any((t) => t.id == toothId) ||
        day.isBefore(DateTime(dob.year, dob.month, dob.day)) ||
        day.isAfter(DateTime(now.year, now.month, now.day))) {
      throw ArgumentError('Ngày mọc hoặc vị trí răng không hợp lệ');
    }
    final remote = teethingRemote;
    if (remote != null) {
      final account = await _account(id);
      if (_ownerEpoch != epoch || _data['parentId'] != owner || !canEditTeething(id)) {
        throw StateError('Quyền truy cập đã thay đổi.');
      }
      if (account != null) {
        await remote.save(account, toothId, day, note: savedNote);
      }
    }
    await _write((d) {
      if (_ownerEpoch != epoch || d['parentId'] != owner || !canEditTeething(id)) {
        throw StateError('Quyền truy cập đã thay đổi.');
      }
      final c = (d['children'] as List).firstWhere(
        (c) => c['id'] == id && c['parentId'] == owner,
      );
      final records = c.putIfAbsent('teeth', () => <dynamic>[]) as List;
      records.removeWhere((r) => r['toothId'] == toothId);
      records.add({
        'toothId': toothId,
        'date': day.toIso8601String(),
        'note': savedNote,
      });
      _teething.markChanged(id);
    });
  }

  Future<void> removeTooth(String id, String toothId) async {
    final owner = _data['parentId'];
    final epoch = _ownerEpoch;
    if (childById(id) == null) throw StateError('Không có quyền sửa hồ sơ');
    if (!canEditTeething(id)) {
      throw StateError('Bạn chỉ có quyền xem mục này');
    }
    final remote = teethingRemote;
    if (remote != null) {
      final account = await _account(id);
      if (_ownerEpoch != epoch || _data['parentId'] != owner || !canEditTeething(id)) {
        throw StateError('Quyền truy cập đã thay đổi.');
      }
      if (account != null) await remote.remove(account, toothId);
    }
    await _write((d) {
      if (_ownerEpoch != epoch || d['parentId'] != owner || !canEditTeething(id)) {
        throw StateError('Quyền truy cập đã thay đổi.');
      }
      final c = (d['children'] as List).firstWhere(
        (c) => c['id'] == id && c['parentId'] == owner,
      );
      (c['teeth'] as List?)?.removeWhere((r) => r['toothId'] == toothId);
      _teething.markChanged(id);
    });
  }

  /// Replaces the local cache with the authenticated backend copy.
  Future<bool> syncTeeth(String childId) async {
    final owner = _data['parentId'];
    final epoch = _ownerEpoch;
    bool sameSession() => _ownerEpoch == epoch && _data['parentId'] == owner;
    bool readable() {
      if (!sameSession()) return false;
      if (canViewTeething(childId)) return true;
      _teething.setStatus(childId, TeethingSyncStatus.noAccess);
      return false;
    }
    final remote = teethingRemote;
    if (remote == null) return false;
    if (!canViewTeething(childId)) {
      _teething.setStatus(childId, TeethingSyncStatus.noAccess);
      return false;
    }
    _teething.setStatus(childId, TeethingSyncStatus.loading);
    final revision = _teething.revision(childId);
    try {
      final account = await _account(childId);
      if (account == null || !readable()) return false;
      final firstSync = !((_data['teethingSynced'] as List?) ?? const [])
          .contains(childId);
      final local = teeth(childId);
      var records = await remote.fetch(account);
      if (!readable()) return false;
      if (_teething.revision(childId) != revision) return false;
      if (firstSync && canEditTeething(childId)) {
        final missing = local.entries
            .where((entry) => !records.containsKey(entry.key))
            .toList();
        if (missing.isNotEmpty) {
          await Future.wait(
            missing.map((entry) async {
              if (!readable() ||
                  !canEditTeething(childId) ||
                  _teething.revision(childId) != revision) {
                return;
              }
              await remote.save(
                account,
                entry.key,
                entry.value,
                note: toothNote(childId, entry.key),
              );
            }),
          );
          if (!readable() || _teething.revision(childId) != revision) {
            return false;
          }
          records = await remote.fetch(account);
        }
      }
      if (!readable()) return false;
      if (childById(childId) == null) return false;
      var applied = false;
      await _write((d) {
        if (!readable() || _teething.revision(childId) != revision) return;
        final child = (d['children'] as List).firstWhere(
          (item) => item['id'] == childId && item['parentId'] == owner,
        );
        child['teeth'] = [
          for (final entry in records.entries)
            {
              'toothId': entry.key,
              'date': entry.value.date.toIso8601String(),
              'note': entry.value.note,
            },
        ];
        final synced = Set<String>.from(d['teethingSynced'] as List? ?? []);
        d['teethingSynced'] = (synced..add(childId)).toList();
        applied = true;
      });
      if (sameSession() && canViewTeething(childId)) {
        _teething.setStatus(childId, TeethingSyncStatus.ready);
      }
      return applied;
    } on AuthException catch (error) {
      if (!readable()) return false;
      if (error.code == 'HTTP_404') {
        await _write((d) {
          if (!sameSession()) return;
          final matches = (d['children'] as List).where(
            (item) => item['id'] == childId && item['parentId'] == owner,
          );
          if (matches.isNotEmpty) {
            matches.first['teeth'] = <dynamic>[];
            matches.first['teethingAccess'] = 'none';
          }
        });
        _teething.setStatus(childId, TeethingSyncStatus.noAccess);
      } else if (error.code == 'NETWORK_ERROR' ||
          error.code.startsWith('HTTP_5')) {
        _teething.setStatus(childId, TeethingSyncStatus.offlineCache);
      } else {
        _teething.setStatus(childId, TeethingSyncStatus.failed);
      }
      return false;
    } catch (_) {
      if (!readable()) return false;
      _teething.setStatus(childId, TeethingSyncStatus.failed);
      return false;
    }
  }

  void _notifyTeethingStatusChanged() => notifyListeners();

  Future<void> saveSharing(
    String id,
    List<Map<String, dynamic>> members,
    List<String> pending,
  ) => saveChild(id, {'members': members, 'pending': pending}).then((_) {});
  String ageLabel(Map<String, dynamic> c) =>
      '${WhoBmiReference.ageMonths(DateTime.parse(c['date_of_birth'] as String), DateTime.now())} tháng';
  double? latest(String id, int metric) {
    final found = records(id).where((r) => r['v$metric'] != null);
    return found.isEmpty ? null : (found.last['v$metric'] as num).toDouble();
  }

  Future<void> resetFixtures() async {
    final next = _DemoFixture.create(DateTime.now());
    await _write((d) {
      d.clear();
      d.addAll(next);
    });
  }

}

/// Owns teething permissions and synchronization bookkeeping while the public
/// API remains on [DemoStore] for backwards compatibility with existing UI.
final class _TeethingStore {
  _TeethingStore(this.root);

  final DemoStore root;
  final Map<String, int> _revisions = {};
  final Map<String, TeethingSyncStatus> _statuses = {};
  void clearStatus() => _statuses.clear();

  String access(String childId) {
    final profile = root._findChild(childId);
    if (profile == null) return 'none';
    if (profile['server'] != true) return 'edit';
    return profile['teethingAccess'] as String? ?? 'none';
  }

  bool canView(String childId) => access(childId) != 'none';
  bool canEdit(String childId) => access(childId) == 'edit';

  void requireEdit(String childId) {
    if (!canEdit(childId)) {
      throw StateError('Bạn chỉ có quyền xem mục này');
    }
  }

  int revision(String childId) => _revisions[childId] ?? 0;
  void markChanged(String childId) {
    _revisions[childId] = revision(childId) + 1;
  }

  TeethingSyncStatus status(String childId) =>
      _statuses[childId] ?? TeethingSyncStatus.idle;

  void setStatus(String childId, TeethingSyncStatus status) {
    if (_statuses[childId] == status) return;
    _statuses[childId] = status;
    root._notifyTeethingStatusChanged();
  }

  Future<void> refreshAccess(String childId) async {
    final owner = root._data['parentId'];
    final epoch = root._ownerEpoch;
    if (root.childById(childId)?['server'] != true ||
        AuthService.instance.user == null) {
      return;
    }
    final serverId = root.serverChildId(childId);
    final response = await AuthService.instance.authorizedRequest(
      'GET',
      '/children',
    );
    final profile = (response['children'] as List)
        .cast<Map>()
        .where((item) => item['id'] == serverId)
        .firstOrNull;
    await root._write((data) {
      if (data['parentId'] != owner || root._ownerEpoch != epoch) return;
      final matches = (data['children'] as List).where(
        (item) => item['id'] == childId && item['parentId'] == owner,
      );
      if (matches.isEmpty) return;
      final child = matches.first as Map;
      child['teethingAccess'] = profile?['teethingAccess'] ?? 'none';
      child['growthAccess'] = profile?['growthAccess'] ?? 'none';
      child['role'] = profile?['role'] ?? child['role'];
      child['access'] = Map<String, dynamic>.from(
        profile?['access'] as Map? ?? const {},
      );
      if (profile == null || profile['teethingAccess'] == 'none') {
        child['teeth'] = <dynamic>[];
      }
    });
  }
}

/// Builds the fictional data used by demo mode and widget tests.
abstract final class _DemoFixture {
  static Map<String, dynamic> create(DateTime now) {
    final today = DateTime(now.year, now.month, now.day);
    Map<String, dynamic> baby(
      String id,
      String parent,
      String name,
      String gender,
      int months,
      List<List<double>> measures,
    ) {
      final birthMonth = DateTime(today.year, today.month - months);
      final birth = DateTime(
        birthMonth.year,
        birthMonth.month,
        today.day.clamp(
          1,
          DateTime(birthMonth.year, birthMonth.month + 1, 0).day,
        ),
      );
      return {
        'id': id,
        'parentId': parent,
        'full_name': name,
        'gender': gender,
        'date_of_birth': birth.toIso8601String(),
        'gestational_weeks': 40,
        'birth_weight_kg': 3.2,
        'teeth': [
          for (final t in PrimaryTooth.all)
            if (t.eruptionMonths.$1 <= months)
              {
                'toothId': t.id,
                'date': DateTime(
                  birth.year,
                  birth.month + t.eruptionMonths.$1,
                  birth.day,
                ).toIso8601String(),
              },
        ],
        'care': {
          'Lượng sữa': months < 12 ? '3/5 bữa' : '2/3 bữa',
          'Tiêm chủng': months < 12 ? 'Còn 1 mũi' : 'Đã cập nhật',
          'Mọc răng': months < 12 ? '2 răng' : '16 răng',
          'Hoạt động': months < 12 ? 'Đạt 2/5' : 'Đạt 4/5',
          'Nhật ký': '1 ghi chú',
        },
        'journal': {
          'childId': id,
          'title': months < 12 ? '$name tập bò' : '$name tự xúc ăn',
          'category': 'Phát triển',
          'date': today.toIso8601String(),
        },
        'records': List.generate(
          measures.length,
          (i) => {
            'date': today
                .subtract(Duration(days: (measures.length - 1 - i) * 28))
                .toIso8601String(),
            'v0': measures[i][0],
            'v1': measures[i][1],
            'v2': measures[i][2],
          },
        ),
        'members': [
          {
            'name': 'Lê Thị Mai',
            'role': 'Bà ngoại',
            'contact': 'ba.mai@example.test',
            'avatar': 'M',
            'permissions': {
              'Lượng sữa': 'view',
              'Tiêm chủng': 'view',
              'Mọc răng': 'view',
              'Nhật ký': 'edit',
              'Hoạt động': 'view',
            },
          },
        ],
        'pending': ['Lời mời · nguoi.cham@example.test'],
      };
    }

    return {
      'version': 1,
      'parentId': null,
      'childId': null,
      'parents': [
        {
          'id': 'parent_mother',
          'fullName': 'Nguyễn Thị Hoa',
          'username': 'hoa_nguyen',
          'email': 'demo@trackchildren.vn',
          'phone': '0900000001',
          'role': 'mother',
          'password': DemoStore.password,
          'notifications': true,
          'biometric': false,
        },
        {
          'id': 'parent_father',
          'fullName': 'Trần Minh Đức',
          'username': 'duc_tran',
          'email': 'bo@trackchildren.vn',
          'phone': '0900000002',
          'role': 'father',
          'password': DemoStore.password,
          'notifications': false,
          'biometric': false,
        },
      ],
      'children': [
        baby('child_an', 'parent_mother', 'Bảo An', 'male', 8, [
          [6.5, 62, 40.5],
          [6.9, 63.5, 41.2],
          [7.2, 65, 41.8],
          [7.6, 66.2, 42.3],
          [7.9, 67.4, 42.8],
          [8.1, 68, 43.2],
          [8.4, 69.5, 43.7],
        ]),
        baby('child_linh', 'parent_mother', 'Gia Linh', 'female', 30, [
          [11.2, 85, 47],
          [11.4, 85.8, 47.2],
          [11.6, 86.6, 47.4],
          [11.9, 87.4, 47.6],
          [12.1, 88.2, 47.8],
          [12.3, 89, 48],
          [12.5, 89.8, 48.2],
        ]),
        baby('child_minh', 'parent_father', 'Minh Khang', 'male', 14, [
          [8, 69, 43],
          [8.2, 70, 43.5],
          [8.5, 71, 44],
          [8.7, 72, 44.4],
          [9, 73, 44.8],
          [9.2, 74, 45.1],
          [9.5, 75, 45.5],
        ]),
      ],
    };
  }
}

/// Reads and writes the store snapshot without owning application state.
final class _DemoLocalCache {
  const _DemoLocalCache(this.key);

  final String key;

  Future<Map<String, dynamic>?> load() async {
    final prefs = await SharedPreferences.getInstance();
    final raw = prefs.getString(key);
    return raw == null
        ? null
        : Map<String, dynamic>.from(jsonDecode(raw) as Map);
  }

  Future<void> save(Map<String, dynamic> data) async {
    final prefs = await SharedPreferences.getInstance();
    if (!await prefs.setString(key, jsonEncode(data))) {
      throw StateError('Không lưu được dữ liệu test');
    }
  }
}

mixin DemoStoreBinding<T extends StatefulWidget> on State<T> {
  bool _demoRefreshScheduled = false;

  @override
  void initState() {
    super.initState();
    DemoStore.instance.addListener(_refreshDemo);
  }

  void _refreshDemo() {
    if (!mounted) return;

    // A remote sync can finish while this subtree is being built. Calling
    // setState directly from ChangeNotifier in that phase makes Flutter throw
    // "setState() or markNeedsBuild() called during build". Coalesce those
    // notifications and rebuild safely after the current frame instead.
    if (SchedulerBinding.instance.schedulerPhase ==
        SchedulerPhase.persistentCallbacks) {
      if (_demoRefreshScheduled) return;
      _demoRefreshScheduled = true;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        _demoRefreshScheduled = false;
        if (mounted) setState(() {});
      });
      return;
    }

    setState(() {});
  }

  @override
  void dispose() {
    DemoStore.instance.removeListener(_refreshDemo);
    super.dispose();
  }
}
