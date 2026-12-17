import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../../core/api/api_exception.dart';
import '../../core/format.dart';
import '../../core/listings/listing.dart';
import '../../core/listings/listing_filters.dart';
import '../../core/listings/listings_repository.dart';
import 'listing_card.dart';
import 'listing_filters_sheet.dart';
import '../../core/widgets/message_view.dart';

/// Browse, search, and filter the public marketplace (FR-015, FR-016, FR-084–FR-086).
class ListingsScreen extends StatefulWidget {
  const ListingsScreen({
    super.key,
    required this.repository,
    required this.onOpenListing,
  });

  final ListingsRepository repository;
  final ValueChanged<Listing> onOpenListing;

  @override
  State<ListingsScreen> createState() => _ListingsScreenState();
}

class _ListingsScreenState extends State<ListingsScreen> {
  static const int _pageSize = 20;

  final _search = TextEditingController();
  Timer? _debounce;

  ListingFilters _filters = const ListingFilters();
  List<Category> _categories = const [];
  List<Listing> _items = const [];
  int _total = 0;
  bool _loading = true;
  bool _loadingMore = false;
  String? _error;
  int _requestId = 0;

  @override
  void initState() {
    super.initState();
    _search.addListener(_onSearchChanged);
    _loadCategories();
    _load();
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _search.removeListener(_onSearchChanged);
    _search.dispose();
    super.dispose();
  }

  void _onSearchChanged() {
    _debounce?.cancel();
    if (_search.text.trim() == _filters.query.trim()) return;
    _debounce = Timer(const Duration(milliseconds: 350), _applySearch);
  }

  void _applySearch() {
    if (!mounted) return;
    final text = _search.text.trim();
    if (text == _filters.query.trim()) return;
    setState(() => _filters = _filters.withQuery(text));
    _load();
  }

  Future<void> _loadCategories() async {
    try {
      final categories = await widget.repository.categories();
      if (mounted) setState(() => _categories = categories);
    } on ApiException {
      // Names fall back to the prettified slug; browsing still works.
    }
  }

  Future<void> _load({bool more = false}) async {
    final requestId = ++_requestId;
    if (more) {
      setState(() => _loadingMore = true);
    } else {
      setState(() {
        _loading = true;
        _error = null;
      });
    }

    try {
      final page = await widget.repository.browse(
        _filters,
        limit: _pageSize,
        offset: more ? _items.length : 0,
      );
      if (!mounted || requestId != _requestId) return;
      setState(() {
        _items = more ? [..._items, ...page.items] : page.items;
        _total = page.total;
        _loading = false;
        _loadingMore = false;
      });
    } on ApiException catch (error) {
      if (!mounted || requestId != _requestId) return;
      if (more && _items.isNotEmpty) {
        setState(() => _loadingMore = false);
        ScaffoldMessenger.maybeOf(context)
            ?.showSnackBar(SnackBar(content: Text(error.message)));
        return;
      }
      setState(() {
        _error = error.message;
        _loading = false;
        _loadingMore = false;
      });
    }
  }

  void _clearAll() {
    _debounce?.cancel();
    _search.clear();
    setState(() => _filters = const ListingFilters());
    _load();
  }

  Future<void> _openFilters() async {
    final result = await showModalBottomSheet<ListingFilters>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      showDragHandle: true,
      builder: (context) =>
          ListingFiltersSheet(initial: _filters, categories: _categories),
    );
    if (result == null || !mounted) return;
    setState(() => _filters = result);
    _load();
  }

  void _sortBy(ListingSort sort) {
    if (sort == _filters.sort) return;
    setState(() => _filters = _filters.withSort(sort));
    _load();
  }

  String _categoryName(String slug) {
    for (final category in _categories) {
      if (category.slug == slug) return category.name;
    }
    return prettifySlug(slug);
  }

  String get _resultLabel {
    if (_total == 0) return 'No listings';
    final noun = _total == 1 ? 'listing' : 'listings';
    final query = _filters.query.trim();
    return query.isEmpty ? '$_total $noun' : '$_total $noun for “$query”';
  }

  bool get _hasMore => _items.length < _total;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(title: const Text('Marketplace')),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
            child: ValueListenableBuilder<TextEditingValue>(
              valueListenable: _search,
              builder: (context, value, _) => TextField(
                key: const ValueKey('listing-search'),
                controller: _search,
                textInputAction: TextInputAction.search,
                onSubmitted: (_) {
                  _debounce?.cancel();
                  _applySearch();
                },
                decoration: InputDecoration(
                  hintText: 'Search listings',
                  prefixIcon: const Icon(Icons.search),
                  suffixIcon: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      if (value.text.isNotEmpty)
                        IconButton(
                          tooltip: 'Clear search',
                          visualDensity: VisualDensity.compact,
                          icon: const Icon(Icons.close),
                          onPressed: () {
                            _search.clear();
                            _debounce?.cancel();
                            _applySearch();
                          },
                        ),
                      IconButton(
                        key: const ValueKey('listing-filters'),
                        tooltip: _filters.activeCount == 0
                            ? 'Filters'
                            : 'Filters · ${_filters.activeCount} active',
                        visualDensity: VisualDensity.compact,
                        onPressed: _openFilters,
                        icon: Badge(
                          isLabelVisible: _filters.activeCount > 0,
                          label: Text(
                            '${_filters.activeCount}',
                            key: const ValueKey('filter-badge'),
                          ),
                          child: Icon(
                            Icons.tune,
                            color: _filters.activeCount > 0
                                ? theme.colorScheme.primary
                                : null,
                          ),
                        ),
                      ),
                      PopupMenuButton<ListingSort>(
                        tooltip: 'Sort listings (${_filters.sort.label})',
                        initialValue: _filters.sort,
                        icon: const Icon(Icons.swap_vert),
                        onSelected: _sortBy,
                        itemBuilder: (context) => [
                          for (final sort in ListingSort.values)
                            PopupMenuItem(value: sort, child: Text(sort.label)),
                        ],
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
          if (!_loading && _error == null)
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 8),
              child: Align(
                alignment: Alignment.centerLeft,
                child: Text(
                  _resultLabel,
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: theme.colorScheme.onSurfaceVariant,
                  ),
                ),
              ),
            ),
          Expanded(child: _buildBody()),
        ],
      ),
    );
  }

  Widget _buildBody() {
    if (_loading) {
      return const Center(child: CircularProgressIndicator());
    }
    if (_error != null) {
      return MessageView(
        icon: Icons.cloud_off_outlined,
        title: 'The listings could not be loaded',
        message: _error!,
        action: FilledButton(
          onPressed: () => _load(),
          child: const Text('Try again'),
        ),
      );
    }
    if (_items.isEmpty) {
      return RefreshIndicator(
        onRefresh: _load,
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          children: [
            const SizedBox(height: 72),
            MessageView(
              icon: Icons.search_off_outlined,
              title: 'No listings match',
              message: 'Try a different search or fewer filters.',
              action: (_filters.hasFilters || _filters.query.isNotEmpty)
                  ? OutlinedButton(
                      onPressed: _clearAll,
                      child: const Text('Clear filters'),
                    )
                  : null,
            ),
          ],
        ),
      );
    }

    return RefreshIndicator(
      onRefresh: _load,
      child: ListView.separated(
        padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
        itemCount: _items.length + (_hasMore ? 1 : 0),
        separatorBuilder: (context, index) => const SizedBox(height: 12),
        itemBuilder: (context, index) {
          if (index == _items.length) {
            return Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Center(
                child: _loadingMore
                    ? const SizedBox(
                        width: 22,
                        height: 22,
                        child: CircularProgressIndicator(strokeWidth: 2.5),
                      )
                    : OutlinedButton(
                        onPressed: () => _load(more: true),
                        child: Text('Load more (${_total - _items.length})'),
                      ),
              ),
            );
          }
          final listing = _items[index];
          return ListingCard(
            listing: listing,
            categoryName: _categoryName(listing.category),
            onTap: () => widget.onOpenListing(listing),
          );
        },
      ),
    );
  }
}
