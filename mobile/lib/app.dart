import 'package:material_ui/material_ui.dart';

import 'core/api/api_client.dart';
import 'core/auth/auth_controller.dart';
import 'core/chats/chats_repository.dart';
import 'core/device/device_files.dart';
import 'core/device/incoming_share.dart';
import 'core/links/link_actions.dart';
import 'core/links/pending_link.dart';
import 'core/listings/listings_repository.dart';
import 'core/offline/connection_monitor.dart';
import 'core/orders/orders_repository.dart';
import 'core/push/push_controller.dart';
import 'core/router/app_router.dart';
import 'core/theme/app_theme.dart';
import 'core/theme/theme_controller.dart';

class AdifyApp extends StatefulWidget {
  const AdifyApp({
    super.key,
    required this.api,
    required this.auth,
    required this.theme,
    required this.connection,
    required this.listings,
    required this.chats,
    required this.orders,
    required this.device,
    required this.incoming,
    this.pendingLink,
    this.linkActions = const ChannelLinkActions(),
    this.push,
  });

  final ApiClient api;
  final AuthController auth;
  final ThemeController theme;
  final ConnectionMonitor connection;
  final ListingsRepository listings;
  final ChatsRepository chats;
  final OrdersRepository orders;
  final DeviceFiles device;
  final IncomingShare incoming;

  /// Links waiting for sign-in or session restore (ADY-063). Without one, the
  /// app keeps its own and links to other hosts are not accepted.
  final PendingLink? pendingLink;

  /// The share sheet and the browser.
  final LinkActions linkActions;

  /// Push notifications (ADY-060); without one, the Profile tab says they are
  /// not available.
  final PushController? push;

  @override
  State<AdifyApp> createState() => _AdifyAppState();
}

class _AdifyAppState extends State<AdifyApp> {
  late final PendingLink _pendingLink =
      widget.pendingLink ?? PendingLink(actions: widget.linkActions);

  late final router = buildRouter(
    auth: widget.auth,
    api: widget.api,
    theme: widget.theme,
    listings: widget.listings,
    chats: widget.chats,
    orders: widget.orders,
    device: widget.device,
    incoming: widget.incoming,
    pendingLink: _pendingLink,
    linkActions: widget.linkActions,
    push: widget.push,
  );

  late final AppLifecycleListener _lifecycle;

  @override
  void initState() {
    super.initState();
    _lifecycle = AppLifecycleListener(
      onResume: () {
        widget.connection.resume();
        widget.push?.resume();
      },
      onHide: widget.connection.pause,
    );
  }

  @override
  void dispose() {
    _lifecycle.dispose();
    router.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return ConnectionScope(
      notifier: widget.connection,
      child: ListenableBuilder(
        listenable: widget.theme,
        builder: (context, _) => MaterialApp.router(
          title: 'Adify',
          debugShowCheckedModeBanner: false,
          theme: AppTheme.light(),
          darkTheme: AppTheme.dark(),
          themeMode: widget.theme.mode,
          routerConfig: router,
        ),
      ),
    );
  }
}
