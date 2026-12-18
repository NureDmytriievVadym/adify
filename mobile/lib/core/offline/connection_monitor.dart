import 'dart:async';

import 'package:flutter/widgets.dart';

import '../api/api_exception.dart';

/// Whether the Adify server can be reached.
///
/// The answer comes from the app's own requests: one that gets no answer turns
/// the app offline, and any answer turns it back online. While offline, the
/// server is asked again every [retryEvery], so that the data syncs without
/// the user doing anything.
class ConnectionMonitor extends ChangeNotifier {
  ConnectionMonitor({
    required this._probe,
    this.retryEvery = const Duration(seconds: 5),
  });

  final Future<void> Function() _probe;
  final Duration retryEvery;

  bool _offline = false;
  bool _paused = false;
  bool _disposed = false;
  Future<void>? _checking;
  Timer? _timer;

  bool get isOffline => _offline;

  /// Reports the outcome of a request.
  void report({required bool reachable}) {
    if (_disposed || _offline == !reachable) return;
    _offline = !reachable;
    notifyListeners();
    _schedule();
  }

  /// Asks the server now. Completes when the answer is known.
  Future<void> check() => _checking ??= _check();

  Future<void> _check() async {
    var reachable = true;
    try {
      await _probe();
    } catch (error) {
      // An error status is an answer too.
      reachable = error is ApiException && error.statusCode != null;
    }
    _checking = null;
    report(reachable: reachable);
    _schedule();
  }

  /// No requests while the app is in the background.
  void pause() {
    _paused = true;
    _timer?.cancel();
  }

  /// The network may have changed while the app was away.
  Future<void> resume() {
    _paused = false;
    return check();
  }

  void _schedule() {
    _timer?.cancel();
    if (!_offline || _paused || _disposed || !hasListeners) return;
    _timer = Timer(retryEvery, check);
  }

  @override
  void addListener(VoidCallback listener) {
    super.addListener(listener);
    if (!(_timer?.isActive ?? false)) _schedule();
  }

  /// Without a screen to update there is nothing to ask the server for.
  @override
  void removeListener(VoidCallback listener) {
    super.removeListener(listener);
    if (!hasListeners) _timer?.cancel();
  }

  @override
  void dispose() {
    _disposed = true;
    _timer?.cancel();
    super.dispose();
  }
}

/// Gives the screens the [ConnectionMonitor]. Without one, as in most widget
/// tests, the app counts as online.
class ConnectionScope extends InheritedNotifier<ConnectionMonitor> {
  const ConnectionScope({
    super.key,
    required ConnectionMonitor super.notifier,
    required super.child,
  });

  /// Rebuilds the caller when the connection changes.
  static bool isOfflineOf(BuildContext context) =>
      context
          .dependOnInheritedWidgetOfExactType<ConnectionScope>()
          ?.notifier
          ?.isOffline ??
      false;

  /// The monitor without listening to it.
  static ConnectionMonitor? maybeRead(BuildContext context) =>
      context.getInheritedWidgetOfExactType<ConnectionScope>()?.notifier;
}

/// For screens that work offline and sync when the connection is back.
mixin OfflineAware<T extends StatefulWidget> on State<T> {
  bool _wasOffline = false;

  bool get isOffline => ConnectionScope.maybeRead(context)?.isOffline ?? false;

  /// Called once each time the app gets back online.
  void onReconnected();

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final offline = ConnectionScope.isOfflineOf(context);
    final reconnected = _wasOffline && !offline;
    _wasOffline = offline;
    if (reconnected) onReconnected();
  }
}
