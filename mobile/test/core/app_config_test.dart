import 'package:adify_mobile/core/config/app_config.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('parses an explicit base URL', () {
    final config = AppConfig.fromEnvironment(
      override: 'https://api.adify.app/api/v1',
    );

    expect(config.apiBaseUrl.scheme, 'https');
    expect(config.apiBaseUrl.host, 'api.adify.app');
    expect(config.apiBaseUrl.path, '/api/v1');
  });

  test('rejects values without a scheme', () {
    expect(
      () => AppConfig.fromEnvironment(override: 'not a url'),
      throwsArgumentError,
    );
  });

  test('falls back to the local development URL on the host machine', () {
    final config = AppConfig.fromEnvironment(override: '');

    expect(config.apiBaseUrl.toString(), 'http://localhost:8000/api/v1');
  });
}
