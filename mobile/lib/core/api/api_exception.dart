/// A rejected or unreachable API call.
///
/// The backend returns FastAPI's standard error envelope, where `detail` is
/// either a message or a list of field errors. Both shapes are flattened into
/// [message] and [fieldErrors] so screens do not parse JSON themselves.
class ApiException implements Exception {
  const ApiException({
    required this.message,
    this.statusCode,
    this.fieldErrors = const {},
  });

  final String message;

  /// HTTP status code, or `null` when the request never reached the server.
  final int? statusCode;

  /// Field name to message, for example `{'email': 'Invalid email address'}`.
  final Map<String, String> fieldErrors;

  bool get isUnauthorized => statusCode == 401;

  @override
  String toString() => 'ApiException(${statusCode ?? 'network'}): $message';
}
