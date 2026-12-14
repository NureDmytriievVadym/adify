import 'listing.dart';

enum ListingSort {
  newest,
  oldest,
  priceAsc,
  priceDesc;

  String get apiValue => switch (this) {
    newest => 'newest',
    oldest => 'oldest',
    priceAsc => 'price_asc',
    priceDesc => 'price_desc',
  };

  String get label => switch (this) {
    newest => 'Newest first',
    oldest => 'Oldest first',
    priceAsc => 'Price: low to high',
    priceDesc => 'Price: high to low',
  };
}

/// The browse filters, mirroring the web client and the `GET /listings` query.
class ListingFilters {
  const ListingFilters({
    this.query = '',
    this.type,
    this.category,
    this.priceMin = '',
    this.priceMax = '',
    this.deliveryMax = '',
    this.ageMin = '',
    this.ageMax = '',
    this.country = '',
    this.socioeconomic = '',
    this.traits = const [],
    this.sort = ListingSort.newest,
  });

  final String query;
  final ListingType? type;

  /// Category slug; `null` means every category.
  final String? category;
  final String priceMin;
  final String priceMax;
  final String deliveryMax;
  final String ageMin;
  final String ageMax;
  final String country;
  final String socioeconomic;
  final List<String> traits;
  final ListingSort sort;

  int get activeCount {
    var count = 0;
    if (type != null) count++;
    if (category != null) count++;
    if (priceMin.isNotEmpty || priceMax.isNotEmpty) count++;
    if (deliveryMax.isNotEmpty) count++;
    if (ageMin.isNotEmpty || ageMax.isNotEmpty) count++;
    if (country.trim().isNotEmpty) count++;
    if (socioeconomic.trim().isNotEmpty) count++;
    if (traits.isNotEmpty) count++;
    return count;
  }

  bool get hasFilters => activeCount > 0;

  ListingFilters withQuery(String value) => _copy(query: value);

  ListingFilters withSort(ListingSort value) => _copy(sort: value);

  Map<String, dynamic> toQuery({int limit = 20, int offset = 0}) => {
    'limit': '$limit',
    if (offset > 0) 'offset': '$offset',
    if (query.trim().isNotEmpty) 'q': query.trim(),
    if (type != null) 'type': type!.apiValue,
    if (category != null) 'category': category,
    if (priceMin.isNotEmpty) 'price_min': priceMin,
    if (priceMax.isNotEmpty) 'price_max': priceMax,
    if (deliveryMax.isNotEmpty) 'delivery_max': deliveryMax,
    if (ageMin.isNotEmpty) 'age_min': ageMin,
    if (ageMax.isNotEmpty) 'age_max': ageMax,
    if (country.trim().isNotEmpty) 'country': country.trim(),
    if (socioeconomic.trim().isNotEmpty) 'socioeconomic': socioeconomic.trim(),
    if (traits.isNotEmpty) 'traits': traits,
    if (sort != ListingSort.newest) 'sort': sort.apiValue,
  };

  ListingFilters _copy({
    String? query,
    ListingType? type,
    String? category,
    String? priceMin,
    String? priceMax,
    String? deliveryMax,
    String? ageMin,
    String? ageMax,
    String? country,
    String? socioeconomic,
    List<String>? traits,
    ListingSort? sort,
  }) => ListingFilters(
    query: query ?? this.query,
    type: type ?? this.type,
    category: category ?? this.category,
    priceMin: priceMin ?? this.priceMin,
    priceMax: priceMax ?? this.priceMax,
    deliveryMax: deliveryMax ?? this.deliveryMax,
    ageMin: ageMin ?? this.ageMin,
    ageMax: ageMax ?? this.ageMax,
    country: country ?? this.country,
    socioeconomic: socioeconomic ?? this.socioeconomic,
    traits: traits ?? this.traits,
    sort: sort ?? this.sort,
  );
}
