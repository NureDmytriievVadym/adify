import 'account.dart';

/// An authenticated session: the short-lived access token plus the account it
/// belongs to. The refresh token never enters this object; it lives in the
/// platform keystore via [TokenStore].
class Session {
  const Session({
    required this.account,
    required this.accessToken,
    required this.expiresAt,
  });

  final Account account;
  final String accessToken;
  final DateTime expiresAt;

  /// Refresh a minute early so an in-flight request does not fail.
  bool get needsRefresh =>
      DateTime.now().isAfter(expiresAt.subtract(const Duration(seconds: 60)));
}
