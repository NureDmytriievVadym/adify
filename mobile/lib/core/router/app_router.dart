import 'package:go_router/go_router.dart';

import '../../features/auth/sign_in_screen.dart';
import '../../features/home/home_screen.dart';
import '../../features/splash/splash_screen.dart';
import '../api/api_client.dart';
import '../auth/auth_controller.dart';
import '../config/app_config.dart';
import '../theme/theme_controller.dart';

abstract final class AppRoutes {
  static const String home = '/';
  static const String signIn = '/sign-in';
}

/// Route table for the foundation of the app. Deep links for listings, chats,
/// and orders (FR-131) will hang off these paths in a later story.
GoRouter buildRouter({
  required AuthController auth,
  required ApiClient api,
  required AppConfig config,
  required ThemeController theme,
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
          return HomeScreen(
            account: account,
            apiBaseUrl: config.apiBaseUrl,
            api: api,
            theme: theme,
            onSignOut: auth.signOut,
          );
        },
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
