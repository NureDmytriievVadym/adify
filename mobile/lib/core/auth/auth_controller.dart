import 'package:flutter/foundation.dart';

import '../api/api_exception.dart';
import 'account.dart';
import 'auth_repository.dart';

enum AuthStatus { restoring, signedOut, signedIn }

/// Observable authentication state for the router and the screens.
class AuthController extends ChangeNotifier {
  AuthController(this._repository) {
    _repository.onSessionExpired = _handleSessionExpired;
  }

  final AuthRepository _repository;

  AuthStatus _status = AuthStatus.restoring;
  String? _notice;
  bool _restoreStarted = false;
  bool _disposed = false;

  AuthStatus get status => _status;

  Account? get account => _repository.currentSession?.account;

  /// Message for the sign-in screen, for example when the stored session could
  /// not be restored because the server was unreachable.
  String? get notice => _notice;

  Future<void> restoreSession() async {
    if (_restoreStarted) return;
    _restoreStarted = true;
    _status = AuthStatus.restoring;
    notifyListeners();

    try {
      final session = await _repository.restore();
      _status = session == null ? AuthStatus.signedOut : AuthStatus.signedIn;
    } on ApiException catch (error) {
      _notice = error.message;
      _status = AuthStatus.signedOut;
    } catch (_) {
      // A broken keystore entry must not trap the user on the splash screen.
      _notice = 'Could not restore your session. Sign in again.';
      _status = AuthStatus.signedOut;
    }
    notifyListeners();
  }

  /// Throws [ApiException] so the form can show the exact server message.
  Future<void> signIn({required String email, required String password}) async {
    _notice = null;
    await _repository.signIn(email: email, password: password);
    _status = AuthStatus.signedIn;
    notifyListeners();
  }

  Future<void> signOut() async {
    await _repository.signOut();
    _status = AuthStatus.signedOut;
    notifyListeners();
  }

  Future<String?> accessToken() => _repository.accessToken();

  void _handleSessionExpired() {
    if (_disposed) return;
    _notice = 'Your session expired. Sign in again.';
    _status = AuthStatus.signedOut;
    notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    _repository.onSessionExpired = null;
    super.dispose();
  }
}
