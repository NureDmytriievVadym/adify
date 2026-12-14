import 'package:go_router/go_router.dart';

import '../../features/auth/sign_in_screen.dart';
import '../../features/listings/listing_detail_screen.dart';
import '../../features/shell/home_shell.dart';
import '../../features/splash/splash_screen.dart';
import '../api/api_client.dart';
import '../auth/auth_controller.dart';
import '../config/app_config.dart';
import '../listings/listings_repository.dart';
import '../theme/theme_controller.dart';

abstract final class AppRoutes {
  static const String home = '/';
  static const String signIn = '/sign-in';
  static String listing(String id) => '/listings/$id';
}

/// Route table for the app. Deep links for listings land on the detail screen;
/// chats and orders hang off here in later tasks (FR-131).
GoRouter buildRouter({
  required AuthController auth,
  required ApiClient api,
  required AppConfig config,
  required ThemeController theme,
  required ListingsRepository listings,
}) {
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
            theme: theme,
            onSignOut: auth.signOut,
            onOpenListing: (id) => context.push(AppRoutes.listing(id)),
          );
        },
      ),
      GoRoute(
        path: '/listings/:id',
        builder: (context, state) => ListingDetailScreen(
          listingId: state.pathParameters['id']!,
          repository: listings,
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
