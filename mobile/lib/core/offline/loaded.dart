import '../api/api_exception.dart';
import 'connection_monitor.dart';
import 'offline_cache.dart';

/// What a screen shows: the server's data, or the latest copy of it.
class Loaded<T> {
  const Loaded(
    this.value, {
    required this.updatedAt,
    this.fromDevice = false,
    this.problem,
  });

  final T value;

  /// When the server sent [value].
  final DateTime updatedAt;

  /// Whether [value] was read from the device rather than from the server.
  final bool fromDevice;

  /// Why [value] could not be refreshed.
  final ApiException? problem;

  Loaded<T> withValue(T value) => Loaded(
    value,
    updatedAt: updatedAt,
    fromDevice: fromDevice,
    problem: problem,
  );
}

/// Fetches from the server, and falls back to what is already on the screen
/// ([current]) or on the device ([saved]) when the server cannot answer.
///
/// While the app is known to be offline, the saved copy opens at once instead
/// of after a timeout; with something on the screen already, the connection is
/// checked again first. Throws [ApiException] when there is nothing to show.
Future<Loaded<T>> loadOrSaved<T>({
  required ConnectionMonitor? connection,
  required Loaded<T>? current,
  required Future<T> Function() fetch,
  required Future<Saved<T>?> Function() saved,
}) async {
  if (connection != null && connection.isOffline && current != null) {
    await connection.check();
  }

  var problem = const ApiException.noConnection();
  if (connection == null || !connection.isOffline) {
    try {
      return Loaded(await fetch(), updatedAt: DateTime.now());
    } on ApiException catch (error) {
      // "Not found" and "not allowed" are answers: a copy must not hide them.
      if (!error.isTemporary) rethrow;
      problem = error;
    }
  }

  if (current != null) {
    return Loaded(
      current.value,
      updatedAt: current.updatedAt,
      fromDevice: current.fromDevice,
      problem: problem,
    );
  }
  final copy = await saved();
  if (copy == null) throw problem;
  return Loaded(
    copy.value,
    updatedAt: copy.savedAt,
    fromDevice: true,
    problem: problem,
  );
}
