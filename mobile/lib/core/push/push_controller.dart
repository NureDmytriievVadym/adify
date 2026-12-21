import 'dart:async';

import 'package:flutter/foundation.dart';

import '../api/api_client.dart';
import '../auth/auth_controller.dart';
import '../links/app_link.dart';
import '../links/pending_link.dart';
import '../router/app_router.dart';
import 'open_screens.dart';
import 'push_prompt_store.dart';
import 'push_service.dart';

/// What the Profile tab says about notifications.
enum PushStatus {
  /// Not known yet: Firebase is still starting.
  checking,

  /// This build has no Firebase options, or Firebase refused them.
  unavailable,

  /// Android shows Adify's notifications.
  on,

  /// The permission was denied, or notifications are off in settings.
  off,
}

/// Push notifications for the signed-in account (ADY-060, FR-128).
///
/// - The device's FCM token is registered with `PUT /push-devices` once the
///   user is signed in (sign-in or restored session), again whenever Firebase
///   rotates it, and on resume if registering failed before.
/// - Signing out first removes it with `DELETE /push-devices/{token}` while the
///   access token is still valid. That is best effort: [AuthController] gives
///   it a few seconds and signs out whatever happens. Leaving the signed-in
///   state, also by an expired session, then invalidates the token at
///   Firebase, so that the previous account's pushes stop arriving. The next
///   account's registration waits for that, or it would register a token that
///   is about to die.
/// - Every tap opens its link through [PendingLink.open], whichever way it
///   came in; one without a link opens the home screen. A tap for the chat
///   or order already on screen reloads it there: opening it again could
///   replace the screen and lose a typed message.
/// - The notification permission is asked for once, after the first sign-in,
///   never at launch. Everything works without it.
class PushController extends ChangeNotifier {
  PushController({
    required this.service,
    required this._api,
    required this._auth,
    required this._links,
    this._prompts,
  });

  final PushService service;
  final ApiClient _api;
  final AuthController _auth;
  final PendingLink _links;
  final PushPromptStore? _prompts;

  PushStatus _status = PushStatus.checking;
  Future<void>? _started;
  bool _running = false;
  bool _disposed = false;
  final List<StreamSubscription<Object>> _subscriptions = [];

  /// How long registering waits for the previous account's token to be
  /// deleted at Firebase.
  static const Duration forgetTokenTimeout = Duration(seconds: 5);
  Future<void>? _forgetting;

  /// Whether a registration stopped waiting for [_forgetting].
  bool _outranDeletion = false;

  /// Reaches the chat or order on screen. Set by the router.
  OpenScreens? openScreens;

  /// The account whose token is registered, or being registered.
  String? _accountId;

  /// The token the backend has for [_accountId], once it said so.
  String? _registered;

  PushStatus get status => _status;

  /// Starts push once; without Firebase options it only reports
  /// [PushStatus.unavailable]. Call it at launch, next to session restore.
  Future<void> start() => _started ??= _start();

  Future<void> _start() async {
    if (!service.available) {
      _setStatus(PushStatus.unavailable);
      return;
    }
    try {
      await service.start();
    } catch (error) {
      debugPrint('Push is off: Firebase did not start ($error).');
      _setStatus(PushStatus.unavailable);
      return;
    }
    if (_disposed) return;
    _running = true;
    _subscriptions
      ..add(service.openedApp.listen((message) => _open(message.link)))
      ..add(service.shownTapped.listen(_open))
      ..add(service.foreground.listen(_showInFront))
      ..add(service.tokenRefreshed.listen(_tokenRefreshed));
    _auth
      ..addListener(_authChanged)
      ..beforeSignOut = _unregister;

    try {
      final launch = await service.launchMessage();
      if (launch != null) _open(launch.link);
    } catch (_) {
      // A broken launch payload must not stop the rest.
    }
    await _refreshStatus();
    _authChanged();
  }

  /// Back in front, for example from the notification settings: the status
  /// may have changed, and a registration that failed offline is retried.
  Future<void> resume() async {
    if (!_running) return;
    await _refreshStatus();
    if (_accountId != null && _registered == null) await _register();
  }

  /// Opens Adify's notification settings, where the user turns them on.
  Future<void> openSettings() async {
    if (!_running) return;
    try {
      await service.openSettings();
    } catch (_) {
      // Nothing to open on this device; the Profile text still explains.
    }
  }

  void _open(String? link) {
    final target = link?.trim() ?? '';
    if (target.isEmpty) {
      _links.openHome();
    } else if (openScreens?.pushArrived(_route(target), tapped: true) != true) {
      _links.open(target);
    }
  }

  /// The app route [link] names, or '' when it has none.
  String _route(String? link) =>
      AppLink.route(link ?? '', site: _links.site) ?? '';

  /// Android shows nothing for a push while Adify is in front, so Adify puts
  /// it up itself, on the push's channel. The chat or order on screen also
  /// loads the news. Only the chat needs no notification then: its message is
  /// plain to see, while a changed order status is easy to miss.
  Future<void> _showInFront(PushMessage message) async {
    final route = _route(message.link);
    final onScreen = openScreens?.pushArrived(route) ?? false;
    if (onScreen && route.startsWith(AppRoutes.chat(''))) return;
    try {
      await service.show(message);
    } catch (error) {
      debugPrint('Could not show a push: $error');
    }
  }

  void _authChanged() {
    final account = _auth.status == AuthStatus.signedIn
        ? _auth.account?.id
        : null;
    if (account == _accountId) return;
    final hadAccount = _accountId != null;
    _accountId = account;
    _registered = null;
    if (account != null) {
      unawaited(_signedIn());
    } else if (hadAccount) {
      _forgetting = _forgetToken();
    }
  }

  Future<void> _signedIn() async {
    await _register();
    await _askOnce();
  }

  Future<void> _register() async {
    final account = _accountId;
    if (account == null) return;
    try {
      await _forgetting?.timeout(
        forgetTokenTimeout,
        onTimeout: () => _outranDeletion = true,
      );
      final token = await service.token();
      if (token == null || token.isEmpty || _accountId != account) return;
      await _api.send(
        'PUT',
        '/push-devices',
        body: {'token': token, 'platform': 'android'},
      );
      if (_accountId == account) _registered = token;
      // For "Send test message" in the Firebase console; debug builds only.
      if (kDebugMode) debugPrint('Push token registered: $token');
    } catch (error) {
      // Offline, or Firebase has no token yet: resume() tries again.
      debugPrint('Push token not registered: $error');
    }
  }

  void _tokenRefreshed(String _) {
    if (_accountId == null) return;
    _registered = null;
    unawaited(_register());
  }

  /// Runs before sign-out, while the session is still valid.
  Future<void> _unregister() async {
    if (_accountId == null) return;
    try {
      final token = _registered ?? await service.token();
      if (token == null || token.isEmpty) return;
      await _api.send('DELETE', '/push-devices/${Uri.encodeComponent(token)}');
      _registered = null;
    } catch (error) {
      debugPrint('Push token not removed: $error');
    }
  }

  Future<void> _forgetToken() async {
    try {
      await service.deleteToken();
    } catch (error) {
      debugPrint('Push token not deleted at Firebase: $error');
    }
    if (_outranDeletion) {
      // An account registered the token that has just been deleted.
      _outranDeletion = false;
      _registered = null;
      unawaited(_register());
    }
  }

  Future<void> _askOnce() async {
    final prompts = _prompts;
    if (prompts == null) return;
    try {
      if (await prompts.asked()) return;
      await prompts.markAsked();
      final granted = await service.requestPermission();
      _setStatus(granted ? PushStatus.on : PushStatus.off);
    } catch (error) {
      debugPrint('Notification permission not asked: $error');
    }
  }

  Future<void> _refreshStatus() async {
    try {
      final enabled = await service.notificationsEnabled();
      _setStatus(enabled ? PushStatus.on : PushStatus.off);
    } catch (_) {
      _setStatus(PushStatus.off);
    }
  }

  void _setStatus(PushStatus status) {
    if (_disposed || status == _status) return;
    _status = status;
    notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    for (final subscription in _subscriptions) {
      subscription.cancel();
    }
    if (_running) {
      _auth.removeListener(_authChanged);
      if (_auth.beforeSignOut == _unregister) _auth.beforeSignOut = null;
    }
    super.dispose();
  }
}
