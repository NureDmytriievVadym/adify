import 'package:adify_mobile/app.dart';
import 'package:adify_mobile/core/api/api_client.dart';
import 'package:adify_mobile/core/auth/auth_controller.dart';
import 'package:adify_mobile/core/auth/auth_repository.dart';
import 'package:adify_mobile/core/device/incoming_share.dart';
import 'package:adify_mobile/core/theme/theme_controller.dart';
import 'package:adify_mobile/features/auth/sign_in_screen.dart';
import 'package:adify_mobile/features/shell/home_shell.dart';
import 'package:adify_mobile/features/splash/splash_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'support/fakes.dart';

/// Launching the app with a stored refresh token must move from the splash
/// to the shell without relying on a route change (same location `/`).
void main() {
  final device = FakeDeviceFiles();

  AdifyApp buildApp(FakeApi api, AuthController auth) => AdifyApp(
    api: api.client,
    auth: auth,
    theme: ThemeController(MemoryThemeStore()),
    connection: FakeConnection().monitor,
    listings: FakeListingsRepository(),
    chats: FakeChatsRepository(),
    orders: FakeOrdersRepository(),
    device: device,
    incoming: IncomingShare(device),
  );

  AuthController controllerFor(FakeApi api, MemoryTokenStore store) {
    final auth = AuthController(AuthRepository(api: api.client, tokens: store));
    api.client.accessTokenProvider = auth.accessToken;
    return auth;
  }

  testWidgets('a stored session restores from the splash to the app', (
    tester,
  ) async {
    final api = FakeApi((request) async {
      if (request.url.path.endsWith('/auth/refresh')) {
        return http.Response(
          tokensJson(access: 'access-2', refresh: 'refresh-2'),
          200,
        );
      }
      return http.Response('{}', 404);
    });
    final store = MemoryTokenStore('refresh-1');
    final auth = controllerFor(api, store);

    await tester.pumpWidget(buildApp(api, auth));
    await tester.pump();
    expect(find.byType(SplashScreen), findsOneWidget);
    expect(find.byType(HomeShell), findsNothing);

    await auth.restoreSession();
    await tester.pumpAndSettle();

    expect(find.byType(SplashScreen), findsNothing);
    expect(find.byType(HomeShell), findsOneWidget);
    expect(find.text('Marketplace'), findsOneWidget);
    expect(store.token, 'refresh-2');
  });

  testWidgets('a rejected stored session lands on sign-in', (tester) async {
    final api = FakeApi(
      (_) async => http.Response(
        '{"detail":"Refresh token is invalid","type":"invalid_refresh_token"}',
        401,
      ),
    );
    final store = MemoryTokenStore('stale');
    final auth = controllerFor(api, store);

    await tester.pumpWidget(buildApp(api, auth));
    await tester.pump();
    await auth.restoreSession();
    await tester.pumpAndSettle();

    expect(find.byType(SignInScreen), findsOneWidget);
    expect(find.text('Sign in to Adify'), findsOneWidget);
    expect(find.byType(SplashScreen), findsNothing);
    expect(store.token, isNull);
  });

  testWidgets('no stored token lands on sign-in', (tester) async {
    final api = FakeApi((_) async => http.Response('{}', 500));
    final auth = controllerFor(api, MemoryTokenStore());

    await tester.pumpWidget(buildApp(api, auth));
    await tester.pump();
    await auth.restoreSession();
    await tester.pumpAndSettle();

    expect(find.byType(SignInScreen), findsOneWidget);
    expect(find.byType(SplashScreen), findsNothing);
  });
}

/// Lets a test read the ApiClient it built while sharing it with auth.
class FakeApi {
  FakeApi(Future<http.Response> Function(http.Request request) handler)
    : client = ApiClient(
        baseUrl: Uri.parse('http://api.test/api/v1'),
        httpClient: MockClient(handler),
      );

  final ApiClient client;
}
