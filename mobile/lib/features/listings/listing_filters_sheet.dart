import 'package:material_ui/material_ui.dart';

import '../../core/listings/listing.dart';
import '../../core/listings/listing_filters.dart';

/// The full filter set from `GET /api/v1/listings`, in one scrollable sheet.
class ListingFiltersSheet extends StatefulWidget {
  const ListingFiltersSheet({
    super.key,
    required this.initial,
    required this.categories,
  });

  final ListingFilters initial;
  final List<Category> categories;

  @override
  State<ListingFiltersSheet> createState() => _ListingFiltersSheetState();
}

class _ListingFiltersSheetState extends State<ListingFiltersSheet> {
  final _priceMin = TextEditingController();
  final _priceMax = TextEditingController();
  final _deliveryMax = TextEditingController();
  final _ageMin = TextEditingController();
  final _ageMax = TextEditingController();
  final _country = TextEditingController();
  final _socioeconomic = TextEditingController();
  final _traits = TextEditingController();

  ListingType? _type;
  String? _category;
  late ListingSort _sort;
  String? _error;

  @override
  void initState() {
    super.initState();
    final initial = widget.initial;
    _priceMin.text = initial.priceMin;
    _priceMax.text = initial.priceMax;
    _deliveryMax.text = initial.deliveryMax;
    _ageMin.text = initial.ageMin;
    _ageMax.text = initial.ageMax;
    _country.text = initial.country;
    _socioeconomic.text = initial.socioeconomic;
    _traits.text = initial.traits.join(', ');
    _type = initial.type;
    _category = initial.category;
    _sort = initial.sort;
  }

  @override
  void dispose() {
    for (final controller in [
      _priceMin,
      _priceMax,
      _deliveryMax,
      _ageMin,
      _ageMax,
      _country,
      _socioeconomic,
      _traits,
    ]) {
      controller.dispose();
    }
    super.dispose();
  }

  bool _money(String value) =>
      RegExp(r'^\d{1,8}(\.\d{1,2})?$').hasMatch(value.trim());

  bool _wholeNumber(String value, int min, int max) {
    final parsed = int.tryParse(value.trim());
    return parsed != null && parsed >= min && parsed <= max;
  }

  void _apply() {
    final priceMin = _priceMin.text.trim();
    final priceMax = _priceMax.text.trim();
    final deliveryMax = _deliveryMax.text.trim();
    final ageMin = _ageMin.text.trim();
    final ageMax = _ageMax.text.trim();
    final country = _country.text.trim();
    final socioeconomic = _socioeconomic.text.trim();
    final traits = _traits.text
        .split(',')
        .map((trait) => trait.trim())
        .where((trait) => trait.isNotEmpty)
        .toList();

    String? error;
    if (priceMin.isNotEmpty && !_money(priceMin)) {
      error = 'Enter a valid minimum price, for example 500 or 499.99.';
    } else if (priceMax.isNotEmpty && !_money(priceMax)) {
      error = 'Enter a valid maximum price, for example 5000.';
    } else if (priceMin.isNotEmpty &&
        priceMax.isNotEmpty &&
        double.parse(priceMin) > double.parse(priceMax)) {
      error = 'The minimum price exceeds the maximum.';
    } else if (deliveryMax.isNotEmpty && !_wholeNumber(deliveryMax, 1, 365)) {
      error = 'Delivery must be between 1 and 365 days.';
    } else if (ageMin.isNotEmpty && !_wholeNumber(ageMin, 0, 120)) {
      error = 'The minimum age must be between 0 and 120.';
    } else if (ageMax.isNotEmpty && !_wholeNumber(ageMax, 0, 120)) {
      error = 'The maximum age must be between 0 and 120.';
    } else if (ageMin.isNotEmpty &&
        ageMax.isNotEmpty &&
        int.parse(ageMin) > int.parse(ageMax)) {
      error = 'The minimum age exceeds the maximum.';
    } else if (traits.length > 20 || traits.any((trait) => trait.length > 50)) {
      error = 'Use up to 20 traits of 1 to 50 characters each.';
    } else if (country.length > 100 || socioeconomic.length > 100) {
      error = 'Use up to 100 characters for the audience fields.';
    }

    if (error != null) {
      setState(() => _error = error);
      return;
    }

    Navigator.pop(
      context,
      ListingFilters(
        query: widget.initial.query,
        type: _type,
        category: _category,
        priceMin: priceMin,
        priceMax: priceMax,
        deliveryMax: deliveryMax,
        ageMin: ageMin,
        ageMax: ageMax,
        country: country,
        socioeconomic: socioeconomic,
        traits: traits,
        sort: _sort,
      ),
    );
  }

  void _reset() {
    Navigator.pop(context, ListingFilters(sort: _sort));
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final activeCategories = widget.categories
        .where((category) => category.active)
        .toList();

    return Padding(
      padding: EdgeInsets.only(bottom: MediaQuery.viewInsetsOf(context).bottom),
      child: SizedBox(
        height: MediaQuery.sizeOf(context).height * 0.82,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 4, 20, 12),
              child: Row(
                children: [
                  Text(
                    'Filters',
                    style: theme.textTheme.titleLarge?.copyWith(
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  const Spacer(),
                  TextButton(onPressed: _reset, child: const Text('Reset')),
                ],
              ),
            ),
            const Divider(height: 1),
            Expanded(
              child: SingleChildScrollView(
                padding: const EdgeInsets.fromLTRB(20, 16, 20, 8),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text('Type', style: theme.textTheme.labelLarge),
                    const SizedBox(height: 8),
                    Wrap(
                      spacing: 8,
                      children: [
                        ChoiceChip(
                          label: const Text('All'),
                          selected: _type == null,
                          onSelected: (_) => setState(() => _type = null),
                        ),
                        ChoiceChip(
                          label: const Text('Offers'),
                          selected: _type == ListingType.offer,
                          onSelected: (_) =>
                              setState(() => _type = ListingType.offer),
                        ),
                        ChoiceChip(
                          label: const Text('Requests'),
                          selected: _type == ListingType.request,
                          onSelected: (_) =>
                              setState(() => _type = ListingType.request),
                        ),
                      ],
                    ),
                    const SizedBox(height: 16),
                    DropdownButtonFormField<String>(
                      initialValue: _category ?? '',
                      decoration: const InputDecoration(labelText: 'Category'),
                      items: [
                        const DropdownMenuItem(
                          value: '',
                          child: Text('All categories'),
                        ),
                        for (final category in activeCategories)
                          DropdownMenuItem(
                            value: category.slug,
                            child: Text(category.name),
                          ),
                      ],
                      onChanged: (value) => setState(
                        () => _category = value == null || value.isEmpty
                            ? null
                            : value,
                      ),
                    ),
                    const SizedBox(height: 16),
                    Text(
                      'Price or budget (UAH)',
                      style: theme.textTheme.labelLarge,
                    ),
                    const SizedBox(height: 8),
                    Row(
                      children: [
                        Expanded(
                          child: TextField(
                            key: const ValueKey('filter-price-min'),
                            controller: _priceMin,
                            keyboardType: const TextInputType.numberWithOptions(
                              decimal: true,
                            ),
                            decoration: const InputDecoration(
                              labelText: 'Minimum',
                            ),
                          ),
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: TextField(
                            key: const ValueKey('filter-price-max'),
                            controller: _priceMax,
                            keyboardType: const TextInputType.numberWithOptions(
                              decimal: true,
                            ),
                            decoration: const InputDecoration(
                              labelText: 'Maximum',
                            ),
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 16),
                    TextField(
                      key: const ValueKey('filter-delivery-max'),
                      controller: _deliveryMax,
                      keyboardType: TextInputType.number,
                      decoration: const InputDecoration(
                        labelText: 'Delivery within (days)',
                      ),
                    ),
                    const SizedBox(height: 16),
                    Text('Target audience', style: theme.textTheme.labelLarge),
                    const SizedBox(height: 8),
                    Row(
                      children: [
                        Expanded(
                          child: TextField(
                            key: const ValueKey('filter-age-min'),
                            controller: _ageMin,
                            keyboardType: TextInputType.number,
                            decoration: const InputDecoration(
                              labelText: 'Age from',
                            ),
                          ),
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: TextField(
                            key: const ValueKey('filter-age-max'),
                            controller: _ageMax,
                            keyboardType: TextInputType.number,
                            decoration: const InputDecoration(
                              labelText: 'Age to',
                            ),
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 12),
                    TextField(
                      controller: _country,
                      textCapitalization: TextCapitalization.words,
                      decoration: const InputDecoration(labelText: 'Country'),
                    ),
                    const SizedBox(height: 12),
                    TextField(
                      controller: _socioeconomic,
                      decoration: const InputDecoration(
                        labelText: 'Socioeconomic background',
                      ),
                    ),
                    const SizedBox(height: 12),
                    TextField(
                      controller: _traits,
                      decoration: const InputDecoration(
                        labelText: 'Traits',
                        helperText: 'Separate traits with commas.',
                      ),
                    ),
                    const SizedBox(height: 16),
                    DropdownButtonFormField<ListingSort>(
                      initialValue: _sort,
                      decoration: const InputDecoration(labelText: 'Sort by'),
                      items: [
                        for (final sort in ListingSort.values)
                          DropdownMenuItem(
                            value: sort,
                            child: Text(sort.label),
                          ),
                      ],
                      onChanged: (value) =>
                          setState(() => _sort = value ?? ListingSort.newest),
                    ),
                    if (_error != null) ...[
                      const SizedBox(height: 16),
                      Text(
                        _error!,
                        key: const ValueKey('filter-error'),
                        style: TextStyle(color: theme.colorScheme.error),
                      ),
                    ],
                  ],
                ),
              ),
            ),
            const Divider(height: 1),
            SafeArea(
              top: false,
              child: Padding(
                padding: const EdgeInsets.fromLTRB(20, 12, 20, 12),
                child: FilledButton(
                  onPressed: _apply,
                  child: const Text('Show results'),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
