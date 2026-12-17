import 'package:adify_mobile/core/api/api_client.dart';
import 'package:adify_mobile/core/api/api_exception.dart';
import 'package:adify_mobile/core/auth/auth_controller.dart';
import 'package:adify_mobile/core/auth/auth_repository.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import '../support/fakes.dart';

void main() {
  AuthController controllerFor(MockClient mock, MemoryTokenStore store) {
    return AuthController(
      AuthRepository(
        api: ApiClient(
          baseUrl: Uri.parse('http://api.test/api/v1'),
          httpClient: mock,
        ),
        tokens: store,
      ),
    );
  }

  test('starts in restoring and signs out quietly without a session', () async {
    final controller = controllerFor(
      MockClient((_) async => http.Response('{}', 500)),
      MemoryTokenStore(),
    );

    expect(controller.status, AuthStatus.restoring);

    await controller.restoreSession();

    expect(controller.status, AuthStatus.signedOut);
    expect(controller.account, isNull);
    expect(controller.notice, isNull);
  });

  test('restores a session and exposes its account', () async {
    final controller = controllerFor(
      MockClient((_) async => http.Response(tokensJson(), 200)),
      MemoryTokenStore('refresh-1'),
    );

    var notifications = 0;
    controller.addListener(() => notifications++);

    await controller.restoreSession();

    expect(controller.status, AuthStatus.signedIn);
    expect(controller.account?.displayName, 'Olena Marchenko');
    expect(controller.account?.role.label, 'Customer');
    expect(notifications, greaterThan(0));
  });

  test(
    'an unreachable server leaves the user on sign-in with a notice',
    () async {
      final controller = controllerFor(
        MockClient((_) async => throw http.ClientException('offline')),
        MemoryTokenStore('refresh-1'),
      );

      await controller.restoreSession();

      expect(controller.status, AuthStatus.signedOut);
      expect(
        controller.notice,
        'Cannot reach the Adify server. Check your connection.',
      );
    },
  );

  test('a rejected stored token is a quiet sign-out, not an error', () async {
    final store = MemoryTokenStore('stale');
    final controller = controllerFor(
      MockClient((_) async => http.Response('{"detail":"invalid"}', 401)),
      store,
    );

    await controller.restoreSession();

    expect(controller.status, AuthStatus.signedOut);
    expect(controller.notice, isNull);
    expect(store.token, isNull);
  });

  test('sign-in and sign-out drive the status machine', () async {
    final store = MemoryTokenStore();
    final controller = controllerFor(
      MockClient((request) async {
        if (request.url.path.endsWith('/auth/sign-out')) {
          return http.Response('', 204);
        }
        return http.Response(tokensJson(), 200);
      }),
      store,
    );

    await controller.signIn(
      email: 'olena.marchenko@demo.adify.app',
      password: 'AdifyDemo123',
    );
    expect(controller.status, AuthStatus.signedIn);
    expect(controller.account, isNotNull);

    await controller.signOut();
    expect(controller.status, AuthStatus.signedOut);
    expect(controller.account, isNull);
    expect(store.token, isNull);
  });

  test(
    'an expired session signs the user out when refresh is rejected',
    () async {
      final store = MemoryTokenStore();
      final controller = controllerFor(
        MockClient((request) async {
          if (request.url.path.endsWith('/auth/refresh')) {
            return http.Response(
              '{"detail":[{"loc":["body"],"msg":"Refresh token is invalid","type":"invalid_refresh_token"}]}',
              401,
            );
          }
          return http.Response(tokensJson(expiresIn: 0), 200);
        }),
        store,
      );

      await controller.signIn(email: 'a@b.co', password: 'secret123');
      expect(controller.status, AuthStatus.signedIn);

      await expectLater(controller.accessToken(), throwsA(isA<ApiException>()));

      expect(controller.status, AuthStatus.signedOut);
      expect(controller.notice, 'Your session expired. Sign in again.');
      expect(store.token, isNull);
    },
  );
}
