import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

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

  /// Told after every request whether the server answered, whatever the answer
  /// was. Wired to the connection monitor in `main.dart`.
  void Function({required bool reachable})? onReachability;

  int _answers = 0;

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
    final request = http.Request(method, resolve(path, query));
    if (body != null) {
      request.headers['content-type'] = 'application/json';
      request.body = jsonEncode(body);
    }
    final response = await _execute(request, authenticated: authenticated);
    final decoded = _decode(response.body);
    if (_isSuccess(response.statusCode)) return decoded;
    throw _error(response.statusCode, decoded);
  }

  /// `multipart/form-data` upload. [uploadTimeout] limits the whole exchange,
  /// for uploads that must not hang when the connection stalls halfway.
  Future<Map<String, dynamic>> postMultipart(
    String path, {
    Map<String, String> fields = const {},
    List<http.MultipartFile> files = const [],
    bool authenticated = true,
    Duration? uploadTimeout,
  }) async {
    final request = http.MultipartRequest('POST', resolve(path));
    request.fields.addAll(fields);
    request.files.addAll(files);
    final response = await _execute(
      request,
      authenticated: authenticated,
      totalTimeout: uploadTimeout,
    );
    final decoded = _decode(response.body);
    if (_isSuccess(response.statusCode)) return _asObject(decoded, path);
    throw _error(response.statusCode, decoded);
  }

  /// Authenticated binary download, used by chat attachments.
  Future<Uint8List> getBytes(String path, {bool authenticated = true}) async {
    final request = http.Request('GET', resolve(path));
    final response = await _execute(request, authenticated: authenticated);
    if (_isSuccess(response.statusCode)) return response.bodyBytes;
    final decoded = _decode(
      utf8.decode(response.bodyBytes, allowMalformed: true),
    );
    throw _error(response.statusCode, decoded);
  }

  void close() => _http.close();

  Future<http.Response> _execute(
    http.BaseRequest request, {
    required bool authenticated,
    Duration? totalTimeout,
  }) async {
    request.headers['accept'] = 'application/json';
    if (authenticated) {
      final token = await accessTokenProvider?.call();
      if (token != null && token.isNotEmpty) {
        request.headers['authorization'] = 'Bearer $token';
      }
    }
    final answersBefore = _answers;
    try {
      final response = await _sendAndRead(request)
          .timeout(totalTimeout ?? timeout);
      _answers++;
      onReachability?.call(reachable: true);
      return response;
    } on TimeoutException {
      _reportUnreachable(answersBefore);
      throw const ApiException(
        message: 'The server did not respond in time. Try again.',
      );
    } on IOException {
      // Also a failed TLS handshake, as behind a Wi-Fi sign-in page.
      _reportUnreachable(answersBefore);
      throw const ApiException.noConnection();
    } on http.ClientException {
      _reportUnreachable(answersBefore);
      throw const ApiException.noConnection();
    }
  }

  /// A request can fail long after it was sent. If another one was answered in
  /// the meantime, the server is reachable and only this request was lost.
  void _reportUnreachable(int answersBefore) {
    if (_answers == answersBefore) onReachability?.call(reachable: false);
  }

  /// The timeout wraps sending as well as reading; `send` alone can hang while
  /// a dropped connection is being retried by the OS.
  Future<http.Response> _sendAndRead(http.BaseRequest request) async {
    final streamed = await _http.send(request);
    return http.Response.fromStream(streamed);
  }

  static bool _isSuccess(int statusCode) =>
      statusCode >= 200 && statusCode < 300;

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
    413 => 'The file is too large.',
    415 => 'This file type is not supported.',
    422 => 'Please check the entered values.',
    429 => 'Too many attempts. Try again later.',
    >= 500 => 'The Adify server had a problem. Try again later.',
    _ => 'Request failed ($statusCode).',
  };
}
