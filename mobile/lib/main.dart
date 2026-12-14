import 'package:flutter/material.dart';

import 'app_colors.dart';
import 'platform/web_keyboard_insets.dart';
import 'services/activity_api.dart';
import 'services/demo_store.dart';
import 'services/sharing_invitations.dart';
import 'services/journal_api.dart';
import 'services/teething_api.dart';
import 'services/progress_review_api.dart';
import 'services/auth_service.dart';
import 'services/push_notifications.dart';
import 'features/notifications/notifications_screen.dart';
import 'services/auth_entry_preferences.dart';
import 'services/vaccination_api.dart';
import 'services/vaccination_schedule.dart';
import 'services/video_insight_api.dart';
import 'services/biometric_service.dart';
import 'features/auth/auth_screen.dart';
import 'features/auth/biometric_lock_screen.dart';
import 'features/child/add_child_profile_screen.dart';
import 'features/child/child_profile_selection_screen.dart';
import 'features/home/home_screen.dart';
import 'features/home/background/background_picker_service.dart';
import 'features/home/background/home_background_repository.dart';

import 'package:flutter/foundation.dart' show kIsWeb;

import 'features/growth/growth_overview.dart';
import 'features/growth/api_growth_repository.dart';
import 'features/growth/growth_tracking_flow.dart';

import 'features/splash/splash_screen.dart';
import 'features/splash/start_screen.dart';
import 'features/splash/native_startup_screen.dart';

Future<void> main(List<String> arguments) async {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(
    WebKeyboardInsets(
      child: TrackChildrenApp(
        initialize: initializeApplication,
        nativeStart: arguments.contains('native-start'),
      ),
    ),
  );
}

/// Start renders while the existing initialization sequence runs.
Future<void> initializeApplication() async {
  await DemoStore.instance.initialize();
  await AuthService.instance.restore();
  await BiometricService.instance.initialize();
  if (!AuthService.instance.signedIn) {
    await DemoStore.instance.logout();
  }
  if (!kIsWeb) {
    PushNotifications.instance.initialize().catchError((_) {});
    try {
      final picker = BackgroundPickerService();
      await picker.recoverInterrupted();
      await const HomeBackgroundRepository().cleanupOrphans(
        keepPending: await picker.recoveryPaths(),
      );
    } catch (_) {
      /* A local media error must not prevent app startup. */
    }
  }
  final vaccinationApi = VaccinationApi();
  DemoStore.vaccinationRemote = vaccinationApi;
  DemoStore.videoInsightRemote = VideoInsightApi();
  DemoStore.progressReviewRemote = ProgressReviewApi();
  DemoStore.activityRemote = AuthService.instance.demoMode ? null : ActivityApi.instance;
  DemoStore.journalRemote = JournalApi();
  DemoStore.teethingRemote = AuthService.instance.demoMode
      ? null
      : TeethingApi();
  // Không chờ: backend tắt thì dùng lịch tiêm có sẵn trong app.
  vaccinationApi.fetchSchedule().then(applyVaccineCatalog).catchError((_) {});
  // Kho hoạt động từ DB; lỗi thì giữ danh sách có sẵn trong app.
  final activityCatalogReady = ActivityApi.instance.refreshCatalog().catchError((_) {});
  // Gửi lên backend các mũi đang chỉ lưu trên máy (vd thêm khi chưa có mạng).
  for (final child in DemoStore.instance.children) {
    DemoStore.instance.syncVaccinations(child['id'] as String);
    activityCatalogReady.then((_) => DemoStore.instance.syncActivities(child['id'] as String));
    DemoStore.instance.syncJournal(child['id'] as String);
    DemoStore.instance.syncTeeth(child['id'] as String);
  }
}

class TrackChildrenApp extends StatefulWidget {
  const TrackChildrenApp({
    this.initialize,
    this.nativeStart = false,
    super.key,
  });
  final Future<void> Function()? initialize;
  final bool nativeStart;

  @override
  State<TrackChildrenApp> createState() => _TrackChildrenAppState();
}

class _TrackChildrenAppState extends State<TrackChildrenApp>
    with WidgetsBindingObserver {
  final _navigatorKey = GlobalKey<NavigatorState>();
  bool _isBiometricLocked = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    if (BiometricService.instance.isEnabled && AuthService.instance.signedIn) {
      _isBiometricLocked = true;
    }
    PushNotifications.instance.onOpen = (id) async {
      if (!AuthService.instance.signedIn) return;
      await _navigatorKey.currentState?.push(
        MaterialPageRoute<void>(
          builder: (_) => NotificationsScreen(initialNotificationId: id),
        ),
      );
    };
    PushNotifications.instance.onForegroundMessage = (message) {
      final context = _navigatorKey.currentContext;
      if (context == null || !mounted) return;
      final title = message.notification?.title ??
          message.data['title'] as String? ??
          'Thông báo mới';
      final body = message.notification?.body ??
          message.data['body'] as String? ??
          '';
      final notificationId = message.data['notification_id'] as String?;
      ScaffoldMessenger.maybeOf(context)?.showSnackBar(
        SnackBar(
          behavior: SnackBarBehavior.floating,
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
          backgroundColor: AppColors.textPrimary,
          content: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  const Icon(
                    Icons.notifications_active_rounded,
                    color: AppColors.primary,
                    size: 18,
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      title,
                      style: const TextStyle(
                        fontWeight: FontWeight.bold,
                        color: Colors.white,
                      ),
                    ),
                  ),
                ],
              ),
              if (body.isNotEmpty) ...[
                const SizedBox(height: 4),
                Text(
                  body,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(fontSize: 13, color: Colors.white70),
                ),
              ],
            ],
          ),
          action: SnackBarAction(
            label: 'Xem',
            textColor: AppColors.primary,
            onPressed: () {
              if (!AuthService.instance.signedIn) return;
              _navigatorKey.currentState?.push(
                MaterialPageRoute<void>(
                  builder: (_) => NotificationsScreen(
                    initialNotificationId: notificationId,
                  ),
                ),
              );
            },
          ),
        ),
      );
    };
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.paused) {
      BiometricService.instance.onAppPaused();
    } else if (state == AppLifecycleState.resumed) {
      if (AuthService.instance.signedIn &&
          BiometricService.instance.onAppResumed()) {
        if (mounted && !_isBiometricLocked) {
          setState(() => _isBiometricLocked = true);
        }
      }
      if (!_isBiometricLocked) {
        _refreshProfiles().ignore();
      }
    }
  }

  Future<void> _refreshProfiles() async {
    final auth = AuthService.instance;
    if (!auth.signedIn || auth.demoMode) return;
    final store = DemoStore.instance;
    store.refreshAuthenticatedChildProfiles().ignore();
    try {
      await auth.currentUser();
    } on AuthException {
      if (auth.signedIn || !mounted) return;
      await store.clearAuthenticatedCache();
      if (mounted && !auth.signedIn) await _showLoginAfterSplash();
    }
  }

  GrowthRepository get _growthRepository =>
      AuthService.instance.signedIn && !AuthService.instance.demoMode
      ? ApiGrowthRepository()
      : MockGrowthRepository();

  Future<void> _logout() async {
    _isBiometricLocked = false;
    final revocation = AuthService.instance.logout();
    SharingInvitations.instance.clear();
    await DemoStore.instance.clearAuthenticatedCache();
    if (!mounted) return;
    await _showLoginAfterSplash();
    final revoked = await revocation;
    if (!revoked && mounted) {
      final context = _navigatorKey.currentContext;
      if (context != null && context.mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text(
              'Đã đăng xuất trên máy. Chưa thu hồi được phiên trên máy chủ do lỗi kết nối.',
            ),
          ),
        );
      }
    }
  }

  Future<void> _showLoginAfterSplash() async {
    bool firstVisit = false;
    try {
      firstVisit = await AuthEntryPreferences().takeFirstVisit();
    } catch (_) {
      // A preference failure must not prevent access to either auth screen.
      firstVisit = true;
    }
    if (!mounted) return;
    if (AuthService.instance.signedIn) {
      await _showChildProfileSelection();
      return;
    }
    _showAuthScreen(initialSignUp: firstVisit);
  }

  void _showAuthScreen({bool initialSignUp = false}) {
    _navigatorKey.currentState?.pushAndRemoveUntil(
      MaterialPageRoute<void>(
        builder: (_) => AuthScreen(
          initialSignUp: initialSignUp,
          onChildProfilePreview: _showChildProfilePreview,
          onLoginSuccess: _showChildProfileSelection,
          onBack: _showStartScreen,
        ),
      ),
      (_) => false,
    );
  }

  void _showStartScreen() {
    _navigatorKey.currentState?.pushAndRemoveUntil(
      MaterialPageRoute<void>(
        builder: (_) => SplashScreen(onLoginRequired: _showLoginAfterSplash),
      ),
      (_) => false,
    );
  }

  void _showDemoHome(String childName) {
    _navigatorKey.currentState?.pushAndRemoveUntil(
      MaterialPageRoute<void>(
        builder: (_) => HomeScreen(childName: childName, onLogout: _logout),
        settings: const RouteSettings(name: '/home'),
      ),
      (_) => false,
    );
  }

  Future<void> _showChildProfileSelection() async {
    if (AuthService.instance.user != null) {
      await DemoStore.instance.bindAuthenticatedUser(
        AuthService.instance.user!,
      );
      if (!AuthService.instance.demoMode) {
        final owner = AuthService.instance.user!['id'] as String;
        try {
          await DemoStore.instance.reloadAuthenticatedChildren();
          if (AuthService.instance.user?['id'] != owner) return;
          // Lời mời chia sẻ hiện ngay trong Thông báo; không chờ để vào app nhanh.
          SharingInvitations.instance.refresh();
        } catch (error) {
          if (mounted) {
            ScaffoldMessenger.maybeOf(_navigatorKey.currentContext ?? context)
                ?.showSnackBar(
                  SnackBar(content: Text('Chưa tải được hồ sơ bé: $error')),
                );
          }
        }
      }
    }
    if (!mounted) return;
    _navigatorKey.currentState?.pushAndRemoveUntil(
      MaterialPageRoute<void>(
        builder: (_) => ChildProfileSelectionScreen(
          onSelectChild: _showDemoHome,
          onAddChild: _showChildProfilePreview,
          onBack: _showAuthScreen,
        ),
      ),
      (_) => false,
    );
  }

  Future<void> _showChildProfilePreview() async {
    if (AuthService.instance.user != null) {
      await DemoStore.instance.bindAuthenticatedUser(
        AuthService.instance.user!,
      );
    }
    if (!mounted) return;
    _navigatorKey.currentState?.push(
      MaterialPageRoute<void>(
        builder: (_) =>
            AddChildProfileScreen(onOpenHomePreview: _showHomePreview),
      ),
    );
  }

  void _showHomePreview(String childName) {
    _navigatorKey.currentState?.push(
      MaterialPageRoute<void>(
        builder: (_) => HomeScreen(childName: childName, onLogout: _logout),
        settings: const RouteSettings(name: '/home'),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      navigatorKey: _navigatorKey,
      title: 'Bé Lớn Khôn',
      debugShowCheckedModeBanner: false,
      routes: {
        '/home': (_) => HomeScreen(
          childName:
              DemoStore.instance.child?['full_name'] as String? ?? 'Bé của bạn',
          onLogout: _logout,
        ),
        '/growth/bmi-detail': (_) => TrackingAssessmentScreen(
          repository: _growthRepository,
          kind: 'bmi',
        ),
        '/growth/head-detail': (_) => TrackingAssessmentScreen(
          repository: _growthRepository,
          kind: 'head',
        ),
        '/growth/length-detail': (_) => TrackingHistoryScreen(
          repository: _growthRepository,
          metric: GrowthMetric.lengthHeight,
        ),
        '/growth/weight-explanation': (_) => TrackingAssessmentScreen(
          repository: _growthRepository,
          kind: 'bmi',
        ),
        '/growth': (_) => GrowthOverview(repository: _growthRepository),
        '/growth/weight-detail': (_) => TrackingHistoryScreen(
          repository: _growthRepository,
          metric: GrowthMetric.weight,
        ),
      },
      builder: (context, child) {
        final mediaQuery = MediaQuery.of(context);
        final content = _isBiometricLocked && AuthService.instance.signedIn
            ? BiometricLockScreen(
                onUnlocked: () {
                  BiometricService.instance.markUnlocked();
                  if (mounted) setState(() => _isBiometricLocked = false);
                  _refreshProfiles().ignore();
                },
              )
            : child!;
        return MediaQuery(
          data: mediaQuery.copyWith(
            textScaler: _AppTextScaler(mediaQuery.textScaler, 1.15),
          ),
          child: content,
        );
      },
      theme: ThemeData(
        useMaterial3: true,
        scaffoldBackgroundColor: AppColors.background,
        colorScheme: ColorScheme.fromSeed(
          seedColor: AppColors.primary,
          surface: AppColors.surface,
        ),
        fontFamily: 'Nunito',
        textTheme: const TextTheme(
          displayLarge: TextStyle(
            fontSize: 30,
            fontWeight: FontWeight.w600,
            color: AppColors.textPrimary,
          ),
          headlineMedium: TextStyle(
            fontSize: 24,
            fontWeight: FontWeight.w600,
            color: AppColors.textPrimary,
          ),
          bodyLarge: TextStyle(fontSize: 16, color: AppColors.textSecondary),
          labelLarge: TextStyle(fontSize: 14, fontWeight: FontWeight.w600),
        ),
      ),
      home: widget.nativeStart
          ? NativeStartupScreen(
              onLoginRequired: _showLoginAfterSplash,
              initialize: widget.initialize,
            )
          : StartScreen(
              onLoginRequired: _showLoginAfterSplash,
              initialize: widget.initialize,
            ),
    );
  }
}

class _AppTextScaler extends TextScaler {
  const _AppTextScaler(this.parent, this.factor);

  final TextScaler parent;
  final double factor;

  @override
  double scale(double fontSize) => parent.scale(fontSize) * factor;

  @override
  double get textScaleFactor => scale(14) / 14;

  @override
  bool operator ==(Object other) =>
      other is _AppTextScaler &&
      other.parent == parent &&
      other.factor == factor;

  @override
  int get hashCode => Object.hash(parent, factor);
}
