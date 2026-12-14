import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;

import 'api_exception.dart';

/// Thin JSON client over the Adify REST API.
///
/// It owns URL resolution, the bearer header, timeouts, and error decoding so
/// feature repositories only deal with domain models.
class ApiClient {
  ApiClient({
    required this.baseUrl,
    http.Client? httpClient,
    this.timeout = const Duration(seconds: 20),
  }) : _http = httpClient ?? http.Client();

  final Uri baseUrl;
  final http.Client _http;
  final Duration timeout;

  /// Supplies the current access token. Wired to the auth controller in
  /// `main.dart` to avoid a dependency cycle.
  Future<String?> Function()? accessTokenProvider;

  Uri resolve(String path, [Map<String, dynamic>? query]) {
    final relative = path.startsWith('/') ? path.substring(1) : path;
    final base = baseUrl.toString().endsWith('/')
        ? baseUrl
        : Uri.parse('$baseUrl/');
    final uri = base.resolve(relative);
    if (query == null || query.isEmpty) return uri;
    return uri.replace(queryParameters: {...uri.queryParameters, ...query});
  }

  Future<Map<String, dynamic>> getJson(
    String path, {
    Map<String, dynamic>? query,
    bool authenticated = true,
  }) async {
    final decoded = await send(
      'GET',
      path,
      query: query,
      authenticated: authenticated,
    );
    return _asObject(decoded, path);
  }

  /// For endpoints whose body is a JSON array, such as `/categories`.
  Future<List<dynamic>> getJsonList(
    String path, {
    Map<String, dynamic>? query,
    bool authenticated = true,
  }) async {
    final decoded = await send(
      'GET',
      path,
      query: query,
      authenticated: authenticated,
    );
    if (decoded is List) return decoded;
    throw ApiException(message: 'Unexpected response from $path.');
  }

  Future<Map<String, dynamic>> postJson(
    String path, {
    Object? body,
    Map<String, dynamic>? query,
    bool authenticated = true,
  }) async {
    final decoded = await send(
      'POST',
      path,
      body: body,
      query: query,
      authenticated: authenticated,
    );
    return _asObject(decoded, path);
  }

  Future<Object?> send(
    String method,
    String path, {
    Object? body,
    Map<String, dynamic>? query,
    bool authenticated = true,
  }) async {
    final request = http.Request(method, resolve(path, query))
      ..headers['accept'] = 'application/json';
    if (body != null) {
      request.headers['content-type'] = 'application/json';
      request.body = jsonEncode(body);
    }
    if (authenticated) {
      final token = await accessTokenProvider?.call();
      if (token != null && token.isNotEmpty) {
        request.headers['authorization'] = 'Bearer $token';
      }
    }

    final http.Response response;
    try {
      response = await http.Response.fromStream(await _http.send(request))
          .timeout(timeout);
    } on TimeoutException {
      throw const ApiException(
        message: 'The server did not respond in time. Try again.',
      );
    } on SocketException {
      throw const ApiException(
        message: 'Cannot reach the Adify server. Check your connection.',
      );
    } on http.ClientException {
      throw const ApiException(
        message: 'Cannot reach the Adify server. Check your connection.',
      );
    }

    final decoded = _decode(response.body);
    if (response.statusCode >= 200 && response.statusCode < 300) {
      return decoded;
    }
    throw _error(response.statusCode, decoded);
  }

  void close() => _http.close();

  static Object? _decode(String body) {
    if (body.isEmpty) return null;
    try {
      return jsonDecode(body);
    } on FormatException {
      return null;
    }
  }

  static Map<String, dynamic> _asObject(Object? decoded, String path) {
    if (decoded is Map<String, dynamic>) return decoded;
    throw ApiException(message: 'Unexpected response from $path.');
  }

  static ApiException _error(int statusCode, Object? decoded) {
    final detail = decoded is Map<String, dynamic> ? decoded['detail'] : null;

    if (detail is String && detail.isNotEmpty) {
      return ApiException(statusCode: statusCode, message: detail);
    }

    if (detail is List && detail.isNotEmpty) {
      final messages = <String>[];
      final fields = <String, String>{};
      for (final entry in detail) {
        if (entry is! Map) continue;
        final message = entry['msg'];
        if (message is! String) continue;
        messages.add(message);
        final loc = entry['loc'];
        if (loc is List) {
          final names = loc
              .whereType<String>()
              .where((part) => part != 'body')
              .toList();
          if (names.isNotEmpty) fields[names.last] = message;
        }
      }
      if (messages.isNotEmpty) {
        return ApiException(
          statusCode: statusCode,
          message: messages.join(' '),
          fieldErrors: fields,
        );
      }
    }

    return ApiException(
      statusCode: statusCode,
      message: _defaultMessage(statusCode),
    );
  }

  static String _defaultMessage(int statusCode) => switch (statusCode) {
    400 => 'The request was rejected.',
    401 => 'Your session has expired. Sign in again.',
    403 => 'You are not allowed to do that.',
    404 => 'Not found.',
    409 => 'This action conflicts with the current state.',
    422 => 'Please check the entered values.',
    429 => 'Too many attempts. Try again later.',
    >= 500 => 'The Adify server had a problem. Try again later.',
    _ => 'Request failed ($statusCode).',
  };
}
