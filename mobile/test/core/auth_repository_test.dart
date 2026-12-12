import 'dart:convert';

import 'package:adify_mobile/core/api/api_client.dart';
import 'package:adify_mobile/core/auth/auth_repository.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import '../support/fakes.dart';

void main() {
  late MemoryTokenStore store;

  setUp(() => store = MemoryTokenStore());

  AuthRepository repositoryFor(MockClient mock, {String? initialToken}) {
    store = MemoryTokenStore(initialToken);
    return AuthRepository(
      api: ApiClient(
        baseUrl: Uri.parse('http://api.test/api/v1'),
        httpClient: mock,
      ),
      tokens: store,
    );
  }

  test(
    'sign-in asks for the token in the body and stores the refresh token',
    () async {
      late http.Request seen;
      final repository = repositoryFor(
        MockClient((request) async {
          seen = request;
          return http.Response(tokensJson(), 200);
        }),
      );

      final session = await repository.signIn(
        email: '  Olena.Marchenko@demo.adify.app ',
        password: 'AdifyDemo123',
      );

      expect(session.account.displayName, 'Olena Marchenko');
      expect(session.account.role.label, 'Customer');
      expect(store.token, 'refresh-1');

      final body = jsonDecode(seen.body) as Map<String, dynamic>;
      expect(seen.url.path, '/api/v1/auth/sign-in');
      expect(body['email'], 'Olena.Marchenko@demo.adify.app');
      expect(body['token_delivery'], 'body');
      expect(seen.headers['authorization'], isNull);
    },
  );

  test(
    'restore returns null without a stored refresh token and makes no call',
    () async {
      var calls = 0;
      final repository = repositoryFor(
        MockClient((_) async {
          calls++;
          return http.Response('{}', 500);
        }),
      );

      expect(await repository.restore(), isNull);
      expect(calls, 0);
    },
  );

  test('restore rotates the stored refresh token', () async {
    final repository = repositoryFor(
      MockClient(
        (_) async => http.Response(
          tokensJson(access: 'access-2', refresh: 'refresh-2'),
          200,
        ),
      ),
      initialToken: 'refresh-1',
    );

    final session = await repository.restore();

    expect(session, isNotNull);
    expect(session!.accessToken, 'access-2');
    expect(store.token, 'refresh-2');
  });

  test(
    'restore clears the keystore when the server rejects the session',
    () async {
      final repository = repositoryFor(
        MockClient(
          (_) async => http.Response(
            '{"detail":[{"loc":["body"],"msg":"Refresh token is invalid","type":"invalid_refresh_token"}]}',
            401,
          ),
        ),
        initialToken: 'stale-refresh',
      );

      expect(await repository.restore(), isNull);
      expect(store.token, isNull);
    },
  );

  test('access token is refreshed silently before it expires', () async {
    var refreshCalls = 0;
    final repository = repositoryFor(
      MockClient((request) async {
        if (request.url.path.endsWith('/auth/refresh')) {
          refreshCalls++;
          return http.Response(
            tokensJson(
              access: 'access-2',
              refresh: 'refresh-2',
              expiresIn: 900,
            ),
            200,
          );
        }
        return http.Response(tokensJson(expiresIn: 0), 200);
      }),
    );

    await repository.signIn(email: 'a@b.co', password: 'secret123');
    expect(refreshCalls, 0);

    expect(await repository.accessToken(), 'access-2');
    expect(refreshCalls, 1);
    expect(store.token, 'refresh-2');
  });

  test(
    'sign-out clears local state even when the API is unreachable',
    () async {
      final repository = repositoryFor(
        MockClient((_) async => throw http.ClientException('offline')),
        initialToken: 'refresh-1',
      );

      await repository.signOut();

      expect(store.token, isNull);
      expect(await repository.accessToken(), isNull);
    },
  );
}
