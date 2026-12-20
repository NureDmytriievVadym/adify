import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../features/auth/sign_in_screen.dart';
import '../../features/chats/chat_screen.dart';
import '../../features/listings/listing_detail_screen.dart';
import '../../features/orders/order_detail_screen.dart';
import '../../features/share/share_screen.dart';
import '../../features/shell/home_shell.dart';
import '../../features/splash/splash_screen.dart';
import '../api/api_client.dart';
import '../auth/auth_controller.dart';
import '../chats/chats_refresh.dart';
import '../chats/chats_repository.dart';
import '../device/device_files.dart';
import '../device/incoming_share.dart';
import '../links/app_link.dart';
import '../links/link_actions.dart';
import '../links/pending_link.dart';
import '../listings/listings_repository.dart';
import '../orders/orders_repository.dart';
import '../theme/theme_controller.dart';

abstract final class AppRoutes {
  static const String home = '/';
  static const String signIn = '/sign-in';
  static const String share = '/share';
  static String listing(String id) => '/listings/$id';
  static String chat(String id) => '/chats/$id';
  static String order(String id) => '/orders/$id';
}

/// A detail route's location: one record ID under its list, as the app itself
/// navigates. `mine` and `new` are web pages, not records.
final RegExp _recordLocation = RegExp(
  r'^/(?:listings|orders|chats)/(?!(?:mine|new)/?$)[^/]+/?$',
);

/// Route table for the app. Moderator and administrator panels are
/// deliberately absent from the Android client (FR-117, UI-007).
///
/// Links for listings, chats, and orders land on their detail screens (FR-131,
/// ADY-063), whether Android opened them (App Links) or [pendingLink] got them.
/// A link that arrives while the session is restored or nobody is signed in
/// waits in [pendingLink] behind the splash or the sign-in screen. Links that
/// Android sends to Adify but that have no screen here open the website.
///
/// Content shared from another app opens the share screen wherever the user is.
/// A signed-out user signs in first and then lands there (ADY-061). It comes
/// before a waiting link.
GoRouter buildRouter({
  required AuthController auth,
  required ApiClient api,
  required ThemeController theme,
  required ListingsRepository listings,
  required ChatsRepository chats,
  required OrdersRepository orders,
  required DeviceFiles device,
  required IncomingShare incoming,
  required PendingLink pendingLink,
  required LinkActions linkActions,
}) {
  final chatsRefresh = ChatsRefresh();

  return GoRouter(
    initialLocation: AppRoutes.home,
    refreshListenable: Listenable.merge([auth, incoming, pendingLink]),
    redirect: (context, state) {
      // Android may pass the whole link, host included; only the path counts.
      final path = state.uri.path;

      // The detail screen this location shows, with a compact web ID turned
      // into the UUID the API knows.
      String? screen;
      if (AppLink.claims(path)) {
        screen =
            AppLink.routeOf(Uri(path: path)) ??
            (_recordLocation.hasMatch(path) ? path : null);
        if (screen == null) {
          // `/listings/mine`, `/listings/<id>/edit`, and the like.
          final site = pendingLink.site;
          if (site != null) {
            linkActions.openWebsite(
              site.replace(
                path: path,
                query: state.uri.hasQuery ? state.uri.query : null,
              ),
            );
          }
          return AppRoutes.home;
        }
      }

      if (auth.status == AuthStatus.restoring) {
        // Building the screen now would load it without a session.
        if (screen == null) return null;
        pendingLink.hold(screen);
        return AppRoutes.home;
      }
      final atSignIn = path == AppRoutes.signIn;
      if (auth.status == AuthStatus.signedOut) {
        if (screen != null) pendingLink.hold(screen);
        return atSignIn ? null : AppRoutes.signIn;
      }
      if (incoming.content != null) {
        return path == AppRoutes.share ? null : AppRoutes.share;
      }
      // The share screen moves on by itself once the content is gone; a
      // waiting link opens wherever it goes next.
      if (path == AppRoutes.share) return null;
      if (screen != null && !pendingLink.opened) {
        // A screen chosen after the link was held, such as the order a share
        // was attached to, wins over it.
        pendingLink.take();
        return screen == path ? null : screen;
      }
      final target = pendingLink.take() ?? screen;
      if (target != null && target != path) return target;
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
            onShare: (listing) => linkActions.share(
              _webLink(pendingLink.site, AppRoutes.listing(listing.id)),
              subject: listing.title,
            ),
            onHome: () => context.go(AppRoutes.home),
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
          onHome: () => context.go(AppRoutes.home),
        ),
      ),
      GoRoute(
        path: '/orders/:id',
        builder: (context, state) => OrderDetailScreen(
          orderId: state.pathParameters['id']!,
          repository: orders,
          device: device,
          onOpenChat: (chatId) => context.push(AppRoutes.chat(chatId)),
          onHome: () => context.go(AppRoutes.home),
        ),
      ),
      GoRoute(
        path: AppRoutes.share,
        builder: (context, state) => ShareScreen(
          incoming: incoming,
          repository: orders,
          onAttached: (orderId, message) {
            ScaffoldMessenger.of(context)
                .showSnackBar(SnackBar(content: Text(message)));
            // Discard first: while content waits, every route leads back here.
            incoming.discard();
            context.go(AppRoutes.order(orderId));
          },
          onClose: () {
            incoming.discard();
            context.go(AppRoutes.home);
          },
        ),
      ),
      GoRoute(
        path: AppRoutes.signIn,
        builder: (context, state) => ListenableBuilder(
          listenable: incoming,
          builder: (context, _) => SignInScreen(
            notice: auth.notice,
            hint: incoming.content == null
                ? null
                : 'Sign in to attach what you shared to an order.',
            onSubmit: ({required String email, required String password}) =>
                auth.signIn(email: email, password: password),
          ),
        ),
      ),
    ],
  );
}

/// The website address of an app [route], for sharing; the bare route when no
/// website is configured.
String _webLink(Uri? site, String route) =>
    site == null ? route : site.replace(path: route).toString();
