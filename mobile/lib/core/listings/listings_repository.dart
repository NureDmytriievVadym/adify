import '../api/api_client.dart';
import 'listing.dart';
import 'listing_filters.dart';

/// Read access to the public marketplace.
abstract interface class ListingsRepository {
  Future<ListingPage> browse(
    ListingFilters filters, {
    int limit = 20,
    int offset = 0,
  });

  Future<Listing> byId(String id);

  Future<List<Category>> categories();
}

class ApiListingsRepository implements ListingsRepository {
  ApiListingsRepository({required this.api});

  final ApiClient api;

  @override
  Future<ListingPage> browse(
    ListingFilters filters, {
    int limit = 20,
    int offset = 0,
  }) async {
    final json = await api.getJson(
      '/listings',
      query: filters.toQuery(limit: limit, offset: offset),
    );
    return ListingPage.fromJson(json);
  }

  @override
  Future<Listing> byId(String id) async =>
      Listing.fromJson(await api.getJson('/listings/$id'));

  @override
  Future<List<Category>> categories() async {
    final items = await api.getJsonList('/categories');
    final categories = items
        .whereType<Map<String, dynamic>>()
        .map(Category.fromJson)
        .toList();
    categories.sort((a, b) => a.position.compareTo(b.position));
    return categories;
  }
}
