/// A signed-in account as exposed by `GET`/`POST /auth/*`.
class Account {
  const Account({
    required this.id,
    required this.displayName,
    required this.email,
    required this.phone,
    required this.role,
    required this.emailVerified,
    required this.phoneVerified,
  });

  factory Account.fromJson(Map<String, dynamic> json) {
    return Account(
      id: _string(json, 'id'),
      displayName: _string(json, 'display_name'),
      email: _string(json, 'email'),
      phone: _string(json, 'phone'),
      role: AccountRole.fromJson(json['role']),
      emailVerified: _bool(json, 'email_verified'),
      phoneVerified: _bool(json, 'phone_verified'),
    );
  }

  final String id;
  final String displayName;
  final String email;
  final String phone;
  final AccountRole role;
  final bool emailVerified;
  final bool phoneVerified;

  /// Two-letter avatar label, for example "OM" for "Olena Marchenko".
  String get initials {
    final parts = displayName
        .trim()
        .split(RegExp(r'\s+'))
        .where((part) => part.isNotEmpty)
        .toList();
    if (parts.isEmpty) return '?';
    if (parts.length == 1) return parts.first.substring(0, 1).toUpperCase();
    return '${parts.first.substring(0, 1)}${parts.last.substring(0, 1)}'
        .toUpperCase();
  }

  static String _string(Map<String, dynamic> json, String key) {
    final value = json[key];
    if (value is String) return value;
    throw FormatException('Missing or invalid "$key" in the account payload.');
  }

  static bool _bool(Map<String, dynamic> json, String key) {
    final value = json[key];
    if (value is bool) return value;
    throw FormatException('Missing or invalid "$key" in the account payload.');
  }
}

enum AccountRole {
  customer,
  provider,
  moderator,
  administrator;

  static AccountRole fromJson(Object? value) => switch (value) {
    'customer' => customer,
    'provider' => provider,
    'moderator' => moderator,
    'administrator' => administrator,
    _ => throw FormatException('Unknown account role: $value'),
  };

  String get label => switch (this) {
    customer => 'Customer',
    provider => 'Provider',
    moderator => 'Moderator',
    administrator => 'Administrator',
  };
}
