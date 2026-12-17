import 'package:material_ui/material_ui.dart';

import 'core/api/api_client.dart';
import 'core/auth/auth_controller.dart';
import 'core/chats/chats_repository.dart';
import 'core/device/device_files.dart';
import 'core/device/incoming_share.dart';
import 'core/listings/listings_repository.dart';
import 'core/orders/orders_repository.dart';
import 'core/router/app_router.dart';
import 'core/theme/app_theme.dart';
import 'core/theme/theme_controller.dart';

class AdifyApp extends StatefulWidget {
  const AdifyApp({
    super.key,
    required this.api,
    required this.auth,
    required this.theme,
    required this.listings,
    required this.chats,
    required this.orders,
    required this.device,
    required this.incoming,
  });

  final ApiClient api;
  final AuthController auth;
  final ThemeController theme;
  final ListingsRepository listings;
  final ChatsRepository chats;
  final OrdersRepository orders;
  final DeviceFiles device;
  final IncomingShare incoming;

  @override
  State<AdifyApp> createState() => _AdifyAppState();
}

class _AdifyAppState extends State<AdifyApp> {
  late final router = buildRouter(
    auth: widget.auth,
    api: widget.api,
    theme: widget.theme,
    listings: widget.listings,
    chats: widget.chats,
    orders: widget.orders,
    device: widget.device,
    incoming: widget.incoming,
  );

  @override
  void dispose() {
    router.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: widget.theme,
      builder: (context, _) => MaterialApp.router(
        title: 'Adify',
        debugShowCheckedModeBanner: false,
        theme: AppTheme.light(),
        darkTheme: AppTheme.dark(),
        themeMode: widget.theme.mode,
        routerConfig: router,
      ),
    );
  }
}
