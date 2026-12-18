import 'dart:async';
import 'dart:io';

import 'package:adify_mobile/core/api/api_client.dart';
import 'package:adify_mobile/core/api/api_exception.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  ApiClient clientFor(MockClient mock) =>
      ApiClient(baseUrl: Uri.parse('http://api.test/api/v1'), httpClient: mock);

  test('resolves paths under the versioned base URL', () async {
    late Uri seen;
    final client = clientFor(
      MockClient((request) async {
        seen = request.url;
        return http.Response('{"status":"ok"}', 200);
      }),
    );

    final json = await client.getJson('/health');

    expect(json, {'status': 'ok'});
    expect(seen.toString(), 'http://api.test/api/v1/health');
  });

  test(
    'keeps the version prefix when the base URL ends with a slash',
    () async {
      late Uri seen;
      final client = ApiClient(
        baseUrl: Uri.parse('http://api.test/api/v1/'),
        httpClient: MockClient((request) async {
          seen = request.url;
          return http.Response('{}', 200);
        }),
      );

      await client.getJson('health');

      expect(seen.toString(), 'http://api.test/api/v1/health');
    },
  );

  test('attaches the bearer token from the provider', () async {
    late http.Request seen;
    final client = clientFor(
      MockClient((request) async {
        seen = request;
        return http.Response('{}', 200);
      }),
    );
    client.accessTokenProvider = () async => 'access-1';

    await client.getJson('/accounts/me');

    expect(seen.headers['authorization'], 'Bearer access-1');
  });

  test(
    'maps a FastAPI field error list into message and field errors',
    () async {
      final client = clientFor(
        MockClient(
          (_) async => http.Response(
            '{"detail":[{"loc":["body","email"],"msg":"value is not a valid email address","type":"value_error"}]}',
            422,
          ),
        ),
      );

      await expectLater(
        client.postJson('/auth/sign-in', body: const {}),
        throwsA(
          isA<ApiException>()
              .having((e) => e.statusCode, 'statusCode', 422)
              .having(
                (e) => e.message,
                'message',
                'value is not a valid email address',
              )
              .having(
                (e) => e.fieldErrors['email'],
                'fieldErrors[email]',
                'value is not a valid email address',
              ),
        ),
      );
    },
  );

  test('maps a string detail into the exception message', () async {
    final client = clientFor(
      MockClient(
        (_) async =>
            http.Response('{"detail":"Invalid email or password"}', 401),
      ),
    );

    await expectLater(
      client.postJson('/auth/sign-in', body: const {}),
      throwsA(
        isA<ApiException>()
            .having((e) => e.isUnauthorized, 'isUnauthorized', true)
            .having((e) => e.message, 'message', 'Invalid email or password'),
      ),
    );
  });

  test('times out when the server never answers', () async {
    final client = ApiClient(
      baseUrl: Uri.parse('http://api.test/api/v1'),
      httpClient: MockClient((_) => Completer<http.Response>().future),
      timeout: const Duration(milliseconds: 50),
    );

    await expectLater(
      client.getJson('/health'),
      throwsA(
        isA<ApiException>().having(
          (e) => e.message,
          'message',
          'The server did not respond in time. Try again.',
        ),
      ),
    );
  });

  test('reports an offline device instead of a raw socket error', () async {
    final client = clientFor(
      MockClient((_) async => throw const SocketException('unreachable')),
    );

    await expectLater(
      client.getJson('/health'),
      throwsA(
        isA<ApiException>()
            .having((e) => e.statusCode, 'statusCode', isNull)
            .having(
              (e) => e.message,
              'message',
              'Cannot reach the Adify server. Check your connection.',
            ),
      ),
    );
  });

  test('reports whether the server answered, whatever it said', () async {
    var up = true;
    final reports = <bool>[];
    final api = ApiClient(
      baseUrl: Uri.parse('http://api.test/api/v1'),
      httpClient: MockClient((_) async {
        if (!up) throw http.ClientException('offline');
        return http.Response('{}', 500);
      }),
    )..onReachability = ({required reachable}) => reports.add(reachable);

    await expectLater(api.getJson('/orders'), throwsA(isA<ApiException>()));
    up = false;
    await expectLater(
      api.getJson('/orders'),
      throwsA(
        isA<ApiException>().having(
          (error) => error.isNoConnection,
          'isNoConnection',
          isTrue,
        ),
      ),
    );

    expect(reports, [true, false]);
  });

  test('a lost request does not outweigh a later answer', () async {
    final lost = Completer<http.Response>();
    final reports = <bool>[];
    final api = ApiClient(
      baseUrl: Uri.parse('http://api.test/api/v1'),
      httpClient: MockClient(
        (request) => request.url.path.endsWith('/slow')
            ? lost.future
            : Future.value(http.Response('{}', 200)),
      ),
    )..onReachability = ({required reachable}) => reports.add(reachable);

    final slow = api.getJson('/slow');
    final failed = expectLater(slow, throwsA(isA<ApiException>()));
    await api.getJson('/health');
    lost.completeError(http.ClientException('reset'));
    await failed;

    expect(reports, [true]);
  });
}
