import 'package:material_ui/material_ui.dart';

import 'app.dart';
import 'core/api/api_client.dart';
import 'core/auth/auth_controller.dart';
import 'core/auth/auth_repository.dart';
import 'core/auth/token_store.dart';
import 'core/chats/chats_repository.dart';
import 'core/config/app_config.dart';
import 'core/listings/listings_repository.dart';
import 'core/offline/connection_monitor.dart';
import 'core/offline/offline_cache.dart';
import 'core/offline/offline_store.dart';
import 'core/orders/orders_repository.dart';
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

  runApp(
    AdifyApp(
      api: api,
      auth: auth,
      theme: theme,
      connection: connection,
      listings: ApiListingsRepository(api: api),
      chats: ApiChatsRepository(api: api, offline: offline),
      orders: ApiOrdersRepository(api: api, offline: offline),
    ),
  );

  // Runs after the first frame so the splash screen is visible while the
  // keystore is read and the refresh token is rotated.
  await auth.restoreSession();
}
