/// A public marketplace listing, as returned by `GET /api/v1/listings`.
class Listing {
  const Listing({
    required this.id,
    required this.type,
    required this.category,
    required this.title,
    required this.description,
    required this.priceUah,
    required this.deliveryDays,
    required this.specs,
    required this.audience,
    required this.owner,
    required this.attachments,
    required this.createdAt,
    required this.status,
    required this.expiryDate,
    required this.expiresAt,
  });

  factory Listing.fromJson(Map<String, dynamic> json) {
    final owner = json['owner'];
    final audience = json['audience'];
    return Listing(
      id: _string(json, 'id'),
      type: ListingType.fromJson(json['type']),
      category: _string(json, 'category'),
      title: _string(json, 'title'),
      description: _string(json, 'description'),
      priceUah: _number(json['price_uah'], 'price_uah'),
      deliveryDays: _optionalInt(json['delivery_days']),
      specs: _list(json['specs'])
          .whereType<Map<String, dynamic>>()
          .map(ListingSpec.fromJson)
          .toList(growable: false),
      audience: audience is Map<String, dynamic>
          ? ListingAudience.fromJson(audience)
          : null,
      owner: ListingOwner.fromJson(
        owner is Map<String, dynamic>
            ? owner
            : throw const FormatException('Missing listing owner.'),
      ),
      attachments: _list(json['attachments'])
          .whereType<Map<String, dynamic>>()
          .map(ListingAttachment.fromJson)
          .toList(growable: false),
      createdAt: _date(json, 'created_at'),
      status: ListingStatus.fromJson(json['status']),
      expiryDate: _date(json, 'expiry_date'),
      expiresAt: _date(json, 'expires_at'),
    );
  }

  final String id;
  final ListingType type;
  final String category;
  final String title;
  final String description;
  final double priceUah;
  final int? deliveryDays;
  final List<ListingSpec> specs;
  final ListingAudience? audience;
  final ListingOwner owner;
  final List<ListingAttachment> attachments;
  final DateTime createdAt;
  final ListingStatus status;
  final DateTime expiryDate;
  final DateTime expiresAt;

  bool get isRequest => type == ListingType.request;

  /// "Budget" for requests, "Price" for offers, matching the web client.
  String get amountLabel => isRequest ? 'Budget' : 'Price';
}

class ListingPage {
  const ListingPage({required this.items, required this.total});

  factory ListingPage.fromJson(Map<String, dynamic> json) => ListingPage(
    items: _list(json['items'])
        .whereType<Map<String, dynamic>>()
        .map(Listing.fromJson)
        .toList(growable: false),
    total: _optionalInt(json['total']) ?? 0,
  );

  final List<Listing> items;
  final int total;
}

enum ListingType {
  request,
  offer;

  static ListingType fromJson(Object? value) => switch (value) {
    'request' => request,
    'offer' => offer,
    _ => throw FormatException('Unknown listing type: $value'),
  };

  String get apiValue => name;

  String get label => switch (this) {
    request => 'Ad request',
    offer => 'Offer',
  };
}

enum ListingStatus {
  active,
  paused,
  expired,
  softDeleted;

  static ListingStatus fromJson(Object? value) => switch (value) {
    'active' => active,
    'paused' => paused,
    'expired' => expired,
    'soft_deleted' => softDeleted,
    _ => throw FormatException('Unknown listing status: $value'),
  };

  String get label => switch (this) {
    active => 'Active',
    paused => 'Paused',
    expired => 'Expired',
    softDeleted => 'Deleted',
  };
}

class ListingOwner {
  const ListingOwner({
    required this.id,
    required this.displayName,
    required this.role,
  });

  factory ListingOwner.fromJson(Map<String, dynamic> json) => ListingOwner(
    id: _string(json, 'id'),
    displayName: _string(json, 'display_name'),
    role: _string(json, 'role'),
  );

  final String id;
  final String displayName;
  final String role;

  String get initials {
    final parts = displayName.trim().split(RegExp(r'\s+'));
    final first = parts.first;
    final last = parts.length > 1 ? parts.last : parts.first;
    return '${first[0]}${last[0]}'.toUpperCase();
  }
}

class ListingAudience {
  const ListingAudience({
    this.ageMin,
    this.ageMax,
    this.country,
    this.socioeconomic,
    this.traits = const [],
  });

  factory ListingAudience.fromJson(Map<String, dynamic> json) =>
      ListingAudience(
        ageMin: _optionalInt(json['age_min']),
        ageMax: _optionalInt(json['age_max']),
        country: json['country'] as String?,
        socioeconomic: json['socioeconomic'] as String?,
        traits: _list(json['traits']).whereType<String>().toList(),
      );

  final int? ageMin;
  final int? ageMax;
  final String? country;
  final String? socioeconomic;
  final List<String> traits;

  bool get isEmpty =>
      ageMin == null &&
      ageMax == null &&
      (country == null || country!.isEmpty) &&
      (socioeconomic == null || socioeconomic!.isEmpty) &&
      traits.isEmpty;

  String get ageRange {
    if (ageMin != null && ageMax != null) return '$ageMin–$ageMax';
    if (ageMin != null) return '$ageMin+';
    if (ageMax != null) return 'up to $ageMax';
    return '';
  }
}

class ListingSpec {
  const ListingSpec({required this.label, required this.value});

  factory ListingSpec.fromJson(Map<String, dynamic> json) =>
      ListingSpec(label: _string(json, 'label'), value: _string(json, 'value'));

  final String label;
  final String value;
}

class ListingAttachment {
  const ListingAttachment({
    required this.id,
    required this.filename,
    required this.contentType,
    required this.size,
  });

  factory ListingAttachment.fromJson(Map<String, dynamic> json) =>
      ListingAttachment(
        id: _string(json, 'id'),
        filename: _string(json, 'filename'),
        contentType: _string(json, 'content_type'),
        size: _optionalInt(json['size']) ?? 0,
      );

  final String id;
  final String filename;
  final String contentType;
  final int size;
}

/// A marketplace category (`GET /api/v1/categories`).
class Category {
  const Category({
    required this.slug,
    required this.name,
    required this.active,
    required this.position,
  });

  factory Category.fromJson(Map<String, dynamic> json) => Category(
    slug: _string(json, 'slug'),
    name: _string(json, 'name'),
    active: json['active'] == true,
    position: _optionalInt(json['position']) ?? 0,
  );

  final String slug;
  final String name;
  final bool active;
  final int position;
}

String _string(Map<String, dynamic> json, String key) {
  final value = json[key];
  if (value is String) return value;
  throw FormatException('Missing or invalid "$key" in the listing payload.');
}

double _number(Object? value, String key) => switch (value) {
  num() => value.toDouble(),
  String() =>
    double.tryParse(value) ??
        (throw FormatException('Invalid "$key" in the listing payload.')),
  _ => throw FormatException('Missing "$key" in the listing payload.'),
};

int? _optionalInt(Object? value) => switch (value) {
  int() => value,
  num() => value.toInt(),
  String() => int.tryParse(value),
  _ => null,
};

DateTime _date(Map<String, dynamic> json, String key) {
  final raw = _string(json, key);
  final parsed = DateTime.tryParse(raw);
  if (parsed == null) {
    throw FormatException('Invalid date in "$key".');
  }
  return parsed;
}

List<dynamic> _list(Object? value) => value is List ? value : const [];
