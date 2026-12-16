import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../features/auth/sign_in_screen.dart';
import '../../features/chats/chat_screen.dart';
import '../../features/listings/listing_detail_screen.dart';
import '../../features/orders/order_detail_screen.dart';
import '../../features/shell/home_shell.dart';
import '../../features/splash/splash_screen.dart';
import '../api/api_client.dart';
import '../auth/auth_controller.dart';
import '../chats/chats_refresh.dart';
import '../chats/chats_repository.dart';
import '../config/app_config.dart';
import '../listings/listings_repository.dart';
import '../orders/orders_repository.dart';
import '../theme/theme_controller.dart';

abstract final class AppRoutes {
  static const String home = '/';
  static const String signIn = '/sign-in';
  static String listing(String id) => '/listings/$id';
  static String chat(String id) => '/chats/$id';
  static String order(String id) => '/orders/$id';
}

/// Route table for the app. Deep links for listings, chats, and orders land
/// on their detail screens (FR-131). Moderator and administrator panels are
/// deliberately absent from the Android client (FR-117, UI-007).
GoRouter buildRouter({
  required AuthController auth,
  required ApiClient api,
  required AppConfig config,
  required ThemeController theme,
  required ListingsRepository listings,
  required ChatsRepository chats,
  required OrdersRepository orders,
}) {
  final chatsRefresh = ChatsRefresh();

  return GoRouter(
    initialLocation: AppRoutes.home,
    refreshListenable: auth,
    redirect: (context, state) {
      if (auth.status == AuthStatus.restoring) return null;
      final atSignIn = state.matchedLocation == AppRoutes.signIn;
      if (auth.status == AuthStatus.signedOut) {
        return atSignIn ? null : AppRoutes.signIn;
      }
      return atSignIn ? AppRoutes.home : null;
    },
    routes: [
      GoRoute(
        path: AppRoutes.home,
        // The root route stays at `/` while a stored session is restored, so
        // refreshListenable only re-runs redirect and would not rebuild this
        // builder. Listening to auth here moves the splash to the shell once
        // restore finishes without needing a location change.
        builder: (context, state) => ListenableBuilder(
          listenable: auth,
          builder: (context, _) {
            if (auth.status == AuthStatus.restoring) {
              return const SplashScreen();
            }
            final account = auth.account;
            if (account == null) return const SizedBox.shrink();
            return HomeShell(
              account: account,
              api: api,
              apiBaseUrl: config.apiBaseUrl,
              repository: listings,
              chats: chats,
              chatsRefresh: chatsRefresh,
              orders: orders,
              theme: theme,
              onSignOut: auth.signOut,
              onOpenListing: (id) => context.push(AppRoutes.listing(id)),
              onOpenChat: (id) => context.push(AppRoutes.chat(id)),
              onOpenOrder: (id) => context.push(AppRoutes.order(id)),
            );
          },
        ),
      ),
      GoRoute(
        path: '/listings/:id',
        builder: (context, state) {
          final listingId = state.pathParameters['id']!;
          return ListingDetailScreen(
            listingId: listingId,
            repository: listings,
            viewerId: auth.account?.id,
            onMessageOwner: () async {
              final chat = await chats.startChat(listingId);
              chatsRefresh.ping();
              if (context.mounted) {
                context.push(AppRoutes.chat(chat.id));
              }
            },
          );
        },
      ),
      GoRoute(
        path: '/chats/:id',
        builder: (context, state) => ChatScreen(
          chatId: state.pathParameters['id']!,
          viewerId: auth.account?.id ?? '',
          repository: chats,
          refresh: chatsRefresh,
        ),
      ),
      GoRoute(
        path: '/orders/:id',
        builder: (context, state) => OrderDetailScreen(
          orderId: state.pathParameters['id']!,
          repository: orders,
          onOpenChat: (chatId) => context.push(AppRoutes.chat(chatId)),
        ),
      ),
      GoRoute(
        path: AppRoutes.signIn,
        builder: (context, state) => SignInScreen(
          notice: auth.notice,
          onSubmit: ({required String email, required String password}) =>
              auth.signIn(email: email, password: password),
        ),
      ),
    ],
  );
}
