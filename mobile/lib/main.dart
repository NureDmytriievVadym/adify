import 'package:material_ui/material_ui.dart';

import 'app.dart';
import 'core/api/api_client.dart';
import 'core/auth/auth_controller.dart';
import 'core/auth/auth_repository.dart';
import 'core/auth/token_store.dart';
import 'core/chats/chats_repository.dart';
import 'core/config/app_config.dart';
import 'core/listings/listings_repository.dart';
import 'core/orders/orders_repository.dart';
import 'core/theme/theme_controller.dart';
import 'core/theme/theme_store.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();

  final config = AppConfig.fromEnvironment();
  final api = ApiClient(baseUrl: config.apiBaseUrl);
  final auth = AuthController(
    AuthRepository(api: api, tokens: SecureTokenStore()),
  );
  api.accessTokenProvider = auth.accessToken;

  final theme = ThemeController(PreferencesThemeStore());
  await theme.load();

  runApp(
    AdifyApp(
      config: config,
      api: api,
      auth: auth,
      theme: theme,
      listings: ApiListingsRepository(api: api),
      chats: ApiChatsRepository(api: api),
      orders: ApiOrdersRepository(api: api),
    ),
  );

  // Runs after the first frame so the splash screen is visible while the
  // keystore is read and the refresh token is rotated.
  await auth.restoreSession();
}
