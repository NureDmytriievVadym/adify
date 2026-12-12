import 'package:adify_mobile/core/api/api_client.dart';
import 'package:adify_mobile/core/auth/auth_controller.dart';
import 'package:adify_mobile/core/auth/auth_repository.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import '../support/fakes.dart';

/// Mirrors the wiring in `main.dart`: the API client asks the auth controller
/// for a token, and the controller delegates to the repository.
void main() {
  test('a restored session is attached to later API calls', () async {
    final store = MemoryTokenStore('refresh-1');
    final requests = <http.Request>[];
    final api = ApiClient(
      baseUrl: Uri.parse('http://api.test/api/v1'),
      httpClient: MockClient((request) async {
        requests.add(request);
        if (request.url.path.endsWith('/auth/refresh')) {
          return http.Response(
            tokensJson(access: 'access-2', refresh: 'refresh-2'),
            200,
          );
        }
        return http.Response('{"ok":true}', 200);
      }),
    );
    final controller = AuthController(AuthRepository(api: api, tokens: store));
    api.accessTokenProvider = controller.accessToken;

    await controller.restoreSession();
    await api.getJson('/accounts/me');

    expect(controller.status, AuthStatus.signedIn);
    expect(requests.last.url.path, '/api/v1/accounts/me');
    expect(requests.last.headers['authorization'], 'Bearer access-2');
    expect(store.token, 'refresh-2');
  });

  test('signed-out calls carry no authorization header', () async {
    final store = MemoryTokenStore();
    final requests = <http.Request>[];
    final api = ApiClient(
      baseUrl: Uri.parse('http://api.test/api/v1'),
      httpClient: MockClient((request) async {
        requests.add(request);
        return http.Response('{"items":[]}', 200);
      }),
    );
    final controller = AuthController(AuthRepository(api: api, tokens: store));
    api.accessTokenProvider = controller.accessToken;

    await controller.restoreSession();
    await api.getJson('/listings');

    expect(requests.last.headers.containsKey('authorization'), isFalse);
  });

  test('a request after sign-out no longer carries the token', () async {
    final store = MemoryTokenStore();
    final requests = <http.Request>[];
    final api = ApiClient(
      baseUrl: Uri.parse('http://api.test/api/v1'),
      httpClient: MockClient((request) async {
        requests.add(request);
        if (request.url.path.endsWith('/auth/sign-out')) {
          return http.Response('', 204);
        }
        return http.Response(tokensJson(), 200);
      }),
    );
    final controller = AuthController(AuthRepository(api: api, tokens: store));
    api.accessTokenProvider = controller.accessToken;

    await controller.signIn(email: 'a@b.co', password: 'secret123');
    await api.getJson('/accounts/me');
    expect(requests.last.headers['authorization'], 'Bearer access-1');

    await controller.signOut();
    await api.getJson('/listings');
    expect(requests.last.headers.containsKey('authorization'), isFalse);
  });
}
