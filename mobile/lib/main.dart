import 'package:material_ui/material_ui.dart';

import 'app.dart';
import 'core/api/api_client.dart';
import 'core/auth/auth_controller.dart';
import 'core/auth/auth_repository.dart';
import 'core/auth/token_store.dart';
import 'core/chats/chats_repository.dart';
import 'core/config/app_config.dart';
import 'core/device/device_files.dart';
import 'core/device/incoming_share.dart';
import 'core/links/link_actions.dart';
import 'core/links/pending_link.dart';
import 'core/listings/listings_repository.dart';
import 'core/offline/connection_monitor.dart';
import 'core/offline/offline_cache.dart';
import 'core/offline/offline_store.dart';
import 'core/orders/orders_repository.dart';
import 'core/push/firebase_push_service.dart';
import 'core/push/push_controller.dart';
import 'core/push/push_prompt_store.dart';
import 'core/push/push_service.dart';
import 'core/theme/theme_controller.dart';
import 'core/theme/theme_store.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();

  final config = AppConfig.fromEnvironment();
  final api = ApiClient(baseUrl: config.apiBaseUrl);
  final offline = OfflineCache(FileOfflineStore());
  final auth = AuthController(
    AuthRepository(api: api, tokens: SecureTokenStore(), offline: offline),
  );
  final connection = ConnectionMonitor(
    probe: () => api
        .getJson('/health', authenticated: false)
        .timeout(const Duration(seconds: 5)),
  );
  api
    ..accessTokenProvider = auth.accessToken
    ..onReachability = connection.report;

  final theme = ThemeController(PreferencesThemeStore());
  await theme.load();

  final device = ChannelDeviceFiles();
  final incoming = IncomingShare(device);
  // Android App Links and, later, tapped notifications (ADY-063).
  const linkActions = ChannelLinkActions();
  final pendingLink = PendingLink(
    site: config.webBaseUrl,
    actions: linkActions,
  );
  // ADY-060: push notifications, when the build has a Firebase project.
  final firebase = config.firebase;
  final push = PushController(
    service: firebase == null
        ? const DisabledPushService()
        : FirebasePushService(firebase),
    api: api,
    auth: auth,
    links: pendingLink,
    prompts: PreferencesPushPromptStore(),
  );

  runApp(
    AdifyApp(
      api: api,
      auth: auth,
      theme: theme,
      connection: connection,
      listings: ApiListingsRepository(api: api),
      chats: ApiChatsRepository(api: api, offline: offline),
      orders: ApiOrdersRepository(api: api, offline: offline),
      device: device,
      incoming: incoming,
      pendingLink: pendingLink,
      linkActions: linkActions,
      push: push,
    ),
  );

  // Runs after the first frame so the splash screen is visible while the
  // keystore is read and the refresh token is rotated. Adify may also have been
  // started from another app's share menu (ADY-061), or by a tapped push
  // (ADY-060), whose link waits in pendingLink until the session is back.
  await Future.wait([auth.restoreSession(), incoming.receive(), push.start()]);
}
