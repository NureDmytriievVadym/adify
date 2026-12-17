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
  }) : isNoConnection = false;

  /// The server could not be reached at all.
  const ApiException.noConnection([
    this.message = 'Cannot reach the Adify server. Check your connection.',
  ]) : statusCode = null,
       fieldErrors = const {},
       isNoConnection = true;

  final String message;

  /// HTTP status code, or `null` when the request never reached the server.
  final int? statusCode;

  /// Field name to message, for example `{'email': 'Invalid email address'}`.
  final Map<String, String> fieldErrors;

  /// Set when there is no way to the server, as in airplane mode. A server that
  /// is reached but answers too late is not this case: the request may have
  /// been carried out.
  final bool isNoConnection;

  /// The server gave no answer, or had a problem of its own. Trying later can
  /// help, and an earlier copy of the data is still worth showing.
  bool get isTemporary {
    final status = statusCode;
    return status == null || status == 429 || status >= 500;
  }

  bool get isUnauthorized => statusCode == 401;

  /// The item does not exist any more, or not for this account.
  bool get isGone => statusCode == 403 || statusCode == 404;

  /// Whether sending the same request again can help: the server was not
  /// reached, failed, or was busy. A refused file stays refused.
  bool get canRetry {
    final status = statusCode;
    return status == null || status >= 500 || status == 401 || status == 429;
  }

  @override
  String toString() => 'ApiException(${statusCode ?? 'network'}): $message';
}
