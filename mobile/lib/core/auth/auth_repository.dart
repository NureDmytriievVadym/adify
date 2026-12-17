import '../api/api_client.dart';
import '../api/api_exception.dart';
import '../offline/offline_cache.dart';
import 'account.dart';
import 'session.dart';
import 'token_store.dart';

/// Owns the token lifecycle: password sign-in, session restore on launch, and
/// silent rotation of the short-lived access token.
///
/// The web client keeps the refresh token in an HttpOnly cookie; the Android
/// client asks for `token_delivery: "body"` and stores it in the keystore.
class AuthRepository {
  AuthRepository({required this.api, required this.tokens, this.offline});

  final ApiClient api;
  final TokenStore tokens;

  /// The account's offline copy, which lives exactly as long as its session.
  final OfflineCache? offline;

  Session? _session;
  String? _refreshToken;
  Future<Session?>? _refreshInFlight;

  Session? get currentSession => _session;

  /// Called when a refresh is rejected for an active session, so the UI can
  /// leave the signed-in state instead of retrying a dead token forever.
  void Function()? onSessionExpired;

  Future<Session> signIn({
    required String email,
    required String password,
  }) async {
    final json = await api.postJson(
      '/auth/sign-in',
      authenticated: false,
      body: {
        'email': email.trim(),
        'password': password,
        'token_delivery': 'body',
      },
    );
    return _accept(json);
  }

  /// Rebuilds the session from the stored refresh token, or returns `null`
  /// when the device has no usable session. Without a connection the account
  /// saved on the device stays signed in, so that its offline copy can be read;
  /// the first request that gets through rotates the token as usual.
  Future<Session?> restore() async {
    final token = await tokens.read();
    if (token == null || token.isEmpty) {
      await offline?.clear();
      return null;
    }
    _refreshToken = token;
    try {
      return await _refreshSession();
    } on ApiException catch (error) {
      if (error.isUnauthorized || error.statusCode == 400) {
        await _clear();
        return null;
      }
      final session = error.isTemporary ? await _offlineSession() : null;
      if (session == null) rethrow;
      return _session = session;
    }
  }

  Future<Session?> _offlineSession() async {
    final account = await offline?.reopen();
    if (account == null) return null;
    try {
      return Session(
        account: Account.fromJson(account),
        accessToken: '',
        expiresAt: DateTime.fromMillisecondsSinceEpoch(0),
      );
    } on FormatException {
      return null;
    }
  }

  /// The access token to attach to API calls, rotated first when it is about
  /// to expire. Returns `null` when nobody is signed in.
  Future<String?> accessToken() async {
    final session = _session;
    if (session == null) return null;
    if (!session.needsRefresh) return session.accessToken;
    final refreshed = await _refreshSession();
    return refreshed?.accessToken;
  }

  Future<void> signOut() async {
    final token = _refreshToken;
    if (token != null) {
      try {
        await api.send(
          'POST',
          '/auth/sign-out',
          authenticated: false,
          body: {'refresh_token': token, 'token_delivery': 'body'},
        );
      } on ApiException {
        // Signing out locally must work even when the server is unreachable.
      }
    }
    await _clear();
  }

  Future<Session?> _refreshSession() {
    final inFlight = _refreshInFlight;
    if (inFlight != null) return inFlight;
    final token = _refreshToken;
    if (token == null || token.isEmpty) return Future<Session?>.value();
    final future = _performRefresh(token);
    _refreshInFlight = future;
    return future.whenComplete(() => _refreshInFlight = null);
  }

  Future<Session> _performRefresh(String token) async {
    try {
      final json = await api.postJson(
        '/auth/refresh',
        authenticated: false,
        body: {'refresh_token': token, 'token_delivery': 'body'},
      );
      return await _accept(json);
    } on ApiException catch (error) {
      if (error.isUnauthorized || error.statusCode == 400) {
        // A rejected refresh means the session is gone. Clear it and tell the
        // app, but stay quiet during startup restore, where this is expected.
        final hadSession = _session != null;
        await _clear();
        if (hadSession) onSessionExpired?.call();
      }
      rethrow;
    }
  }

  Future<Session> _accept(Map<String, dynamic> json) async {
    final accessToken = json['access_token'];
    final expiresIn = json['expires_in'];
    final accountJson = json['account'];
    if (accessToken is! String ||
        expiresIn is! int ||
        accountJson is! Map<String, dynamic>) {
      throw const ApiException(message: 'Unexpected authentication response.');
    }

    final refreshToken = json['refresh_token'];
    if (refreshToken is String && refreshToken.isNotEmpty) {
      _refreshToken = refreshToken;
      await tokens.write(refreshToken);
    }

    final session = Session(
      account: Account.fromJson(accountJson),
      accessToken: accessToken,
      expiresAt: DateTime.now().add(Duration(seconds: expiresIn)),
    );
    _session = session;
    await offline?.open(accountJson);
    return session;
  }

  Future<void> _clear() async {
    _session = null;
    _refreshToken = null;
    await tokens.clear();
    await offline?.clear();
  }
}
