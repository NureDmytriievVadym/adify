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

  final device = ChannelDeviceFiles();
  final incoming = IncomingShare(device);

  runApp(
    AdifyApp(
      api: api,
      auth: auth,
      theme: theme,
      listings: ApiListingsRepository(api: api),
      chats: ApiChatsRepository(api: api),
      orders: ApiOrdersRepository(api: api),
      device: device,
      incoming: incoming,
    ),
  );

  // Runs after the first frame so the splash screen is visible while the
  // keystore is read and the refresh token is rotated. Adify may also have been
  // started from another app's share menu (ADY-061).
  await Future.wait([auth.restoreSession(), incoming.receive()]);
}
