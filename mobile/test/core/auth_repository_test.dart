import 'dart:convert';

import 'package:adify_mobile/core/api/api_client.dart';
import 'package:adify_mobile/core/auth/auth_repository.dart';
import 'package:adify_mobile/core/auth/token_store.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class MemoryTokenStore implements TokenStore {
  MemoryTokenStore([this.token]);

  String? token;

  @override
  Future<void> clear() async => token = null;

  @override
  Future<String?> read() async => token;

  @override
  Future<void> write(String value) async => token = value;
}

Map<String, dynamic> _account({String role = 'customer'}) => {
  'id': '0f1b9c1e-0000-4000-8000-000000000001',
  'display_name': 'Olena Marchenko',
  'public_slug': null,
  'email': 'olena.marchenko@demo.adify.app',
  'phone': '+380671234567',
  'role': role,
  'status': 'active',
  'email_verified': true,
  'phone_verified': true,
  'created_at': '2026-01-01T00:00:00Z',
};

String _tokens({
  String access = 'access-1',
  String refresh = 'refresh-1',
  int expiresIn = 900,
  String role = 'customer',
}) => jsonEncode({
  'access_token': access,
  'token_type': 'bearer',
  'expires_in': expiresIn,
  'refresh_token': refresh,
  'account': _account(role: role),
});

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
          return http.Response(_tokens(), 200);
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
          _tokens(access: 'access-2', refresh: 'refresh-2'),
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
            _tokens(access: 'access-2', refresh: 'refresh-2', expiresIn: 900),
            200,
          );
        }
        return http.Response(_tokens(expiresIn: 0), 200);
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
