import 'package:go_router/go_router.dart';

import '../../features/auth/sign_in_screen.dart';
import '../../features/chats/chat_screen.dart';
import '../../features/listings/listing_detail_screen.dart';
import '../../features/shell/home_shell.dart';
import '../../features/splash/splash_screen.dart';
import '../api/api_client.dart';
import '../auth/auth_controller.dart';
import '../chats/chats_refresh.dart';
import '../chats/chats_repository.dart';
import '../config/app_config.dart';
import '../listings/listings_repository.dart';
import '../theme/theme_controller.dart';

abstract final class AppRoutes {
  static const String home = '/';
  static const String signIn = '/sign-in';
  static String listing(String id) => '/listings/$id';
  static String chat(String id) => '/chats/$id';
}

/// Route table for the app. Deep links for listings and chats land on their
/// detail screens; orders hang off here in a later task (FR-131).
GoRouter buildRouter({
  required AuthController auth,
  required ApiClient api,
  required AppConfig config,
  required ThemeController theme,
  required ListingsRepository listings,
  required ChatsRepository chats,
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
        builder: (context, state) {
          final account = auth.account;
          if (auth.status == AuthStatus.restoring || account == null) {
            return const SplashScreen();
          }
          return HomeShell(
            account: account,
            api: api,
            apiBaseUrl: config.apiBaseUrl,
            repository: listings,
            chats: chats,
            chatsRefresh: chatsRefresh,
            theme: theme,
            onSignOut: auth.signOut,
            onOpenListing: (id) => context.push(AppRoutes.listing(id)),
            onOpenChat: (id) => context.push(AppRoutes.chat(id)),
          );
        },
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
