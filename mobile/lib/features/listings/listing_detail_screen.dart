import 'package:material_ui/material_ui.dart';

import '../../core/api/api_exception.dart';
import '../../core/format.dart';
import '../../core/listings/listing.dart';
import '../../core/listings/listings_repository.dart';
import '../../core/widgets/message_view.dart';

/// A public listing's full detail: placement, audience, owner, and dates.
class ListingDetailScreen extends StatefulWidget {
  const ListingDetailScreen({
    super.key,
    required this.listingId,
    required this.repository,
    this.viewerId,
    this.onMessageOwner,
    this.onShare,
    this.onHome,
  });

  final String listingId;
  final ListingsRepository repository;

  /// The signed-in account; used to hide "Message owner" on own listings.
  final String? viewerId;

  /// Starts (or reopens) a chat with the listing owner and opens it.
  final Future<void> Function()? onMessageOwner;

  /// Opens the Android share sheet with the listing's web link (ADY-063).
  final ValueChanged<Listing>? onShare;

  /// The way out when no screen is below this one, as after a link (ADY-063).
  final VoidCallback? onHome;

  @override
  State<ListingDetailScreen> createState() => _ListingDetailScreenState();
}

class _ListingDetailScreenState extends State<ListingDetailScreen> {
  Listing? _listing;
  String? _error;
  String? _categoryName;
  bool _loading = true;
  bool _startingChat = false;
  int _requestId = 0;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final requestId = ++_requestId;
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final listing = await widget.repository.byId(widget.listingId);
      if (!mounted || requestId != _requestId) return;
      setState(() {
        _listing = listing;
        _loading = false;
      });
      _loadCategoryName(listing.category);
    } on ApiException catch (error) {
      if (!mounted || requestId != _requestId) return;
      setState(() {
        _error = error.message;
        _loading = false;
      });
    }
  }

  Future<void> _loadCategoryName(String slug) async {
    try {
      final categories = await widget.repository.categories();
      for (final category in categories) {
        if (category.slug == slug) {
          if (mounted) setState(() => _categoryName = category.name);
          return;
        }
      }
    } on ApiException {
      // The prettified slug is a fine fallback.
    }
  }

  Future<void> _startChat() async {
    final openChat = widget.onMessageOwner;
    if (openChat == null || _startingChat) return;
    setState(() => _startingChat = true);
    try {
      await openChat();
    } on ApiException catch (error) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(error.message)));
      }
    } finally {
      if (mounted) setState(() => _startingChat = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final listing = _listing;
    final onShare = widget.onShare;
    return Scaffold(
      appBar: AppBar(
        leading: widget.onHome == null || Navigator.of(context).canPop()
            ? null
            : IconButton(
                tooltip: 'Home',
                onPressed: widget.onHome,
                icon: const Icon(Icons.home_outlined),
              ),
        title: const Text('Listing'),
        actions: [
          if (onShare != null && listing != null && _error == null)
            IconButton(
              key: const ValueKey('listing-share'),
              tooltip: 'Share',
              onPressed: () => onShare(listing),
              icon: const Icon(Icons.share_outlined),
            ),
        ],
      ),
      body: _buildBody(),
    );
  }

  Widget _buildBody() {
    if (_loading) {
      return const Center(child: CircularProgressIndicator());
    }
    final listing = _listing;
    if (_error != null || listing == null) {
      return MessageView(
        icon: Icons.search_off_outlined,
        title: 'This listing is not available',
        message: _error ?? 'It may have been removed.',
        action: FilledButton(onPressed: _load, child: const Text('Try again')),
      );
    }

    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return ListView(
      padding: const EdgeInsets.fromLTRB(20, 12, 20, 32),
      children: [
        Row(
          children: [
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
              decoration: BoxDecoration(
                color: listing.isRequest
                    ? scheme.surfaceContainerHighest
                    : scheme.primaryContainer,
                borderRadius: BorderRadius.circular(999),
              ),
              child: Text(
                listing.type.label,
                style: theme.textTheme.labelSmall?.copyWith(
                  fontWeight: FontWeight.w600,
                ),
              ),
            ),
            const SizedBox(width: 8),
            if (listing.status != ListingStatus.active)
              Text(
                listing.status.label,
                style: theme.textTheme.labelSmall?.copyWith(
                  color: scheme.error,
                ),
              ),
          ],
        ),
        const SizedBox(height: 12),
        Text(
          listing.title,
          style: theme.textTheme.headlineSmall?.copyWith(
            fontWeight: FontWeight.w700,
            height: 1.2,
          ),
        ),
        const SizedBox(height: 16),
        Row(
          crossAxisAlignment: CrossAxisAlignment.end,
          children: [
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    listing.amountLabel,
                    style: theme.textTheme.bodySmall?.copyWith(
                      color: scheme.onSurfaceVariant,
                    ),
                  ),
                  Text(
                    formatUah(listing.priceUah),
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: theme.textTheme.headlineSmall?.copyWith(
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ],
              ),
            ),
            const SizedBox(width: 12),
            Column(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                Text(
                  'Delivery',
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: scheme.onSurfaceVariant,
                  ),
                ),
                Text(
                  formatDelivery(listing.deliveryDays),
                  style: theme.textTheme.bodyMedium,
                ),
              ],
            ),
          ],
        ),
        const SizedBox(height: 20),
        Card(
          child: ListTile(
            contentPadding: const EdgeInsets.symmetric(
              horizontal: 16,
              vertical: 6,
            ),
            leading: CircleAvatar(
              backgroundColor: scheme.primary,
              child: Text(
                listing.owner.initials,
                style: const TextStyle(
                  color: Colors.white,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ),
            title: Text(listing.owner.displayName),
            subtitle: Text(_roleLabel(listing.owner.role)),
          ),
        ),
        if (widget.onMessageOwner != null &&
            listing.owner.id != widget.viewerId) ...[
          const SizedBox(height: 12),
          FilledButton.icon(
            key: const ValueKey('message-owner'),
            onPressed: _startingChat ? null : _startChat,
            icon: _startingChat
                ? SizedBox(
                    width: 18,
                    height: 18,
                    child: CircularProgressIndicator(
                      strokeWidth: 2,
                      color: theme.colorScheme.onPrimary,
                    ),
                  )
                : const Icon(Icons.chat_bubble_outline),
            label: const Text('Message owner'),
          ),
        ],
        const SizedBox(height: 24),
        _Section(
          title: 'Details',
          child: Column(
            children: [
              _DetailRow(label: 'Category', value: _categoryLabel(listing)),
              _DetailRow(
                label: 'Posted',
                value: formatDay(listing.createdAt.toLocal()),
              ),
              _DetailRow(
                label: 'Expires',
                value: formatDay(listing.expiryDate),
              ),
            ],
          ),
        ),
        const SizedBox(height: 24),
        _Section(
          title: 'Description',
          child: Text(
            listing.description,
            style: theme.textTheme.bodyMedium?.copyWith(height: 1.5),
          ),
        ),
        if (listing.audience != null && !listing.audience!.isEmpty) ...[
          const SizedBox(height: 24),
          _Section(
            title: 'Target audience',
            child: _AudienceView(audience: listing.audience!),
          ),
        ],
        if (listing.specs.isNotEmpty) ...[
          const SizedBox(height: 24),
          _Section(
            title: 'Placement',
            child: Column(
              children: [
                for (final spec in listing.specs)
                  _DetailRow(label: spec.label, value: spec.value),
              ],
            ),
          ),
        ],
        if (listing.attachments.isNotEmpty) ...[
          const SizedBox(height: 24),
          _Section(
            title: 'Attachments',
            child: Column(
              children: [
                for (final attachment in listing.attachments)
                  ListTile(
                    dense: true,
                    contentPadding: EdgeInsets.zero,
                    leading: const Icon(Icons.attach_file),
                    title: Text(attachment.filename),
                    subtitle: Text(formatSize(attachment.size)),
                  ),
              ],
            ),
          ),
        ],
      ],
    );
  }

  String _roleLabel(String role) => switch (role) {
    'provider' => 'Provider',
    'customer' => 'Customer',
    'administrator' => 'Administrator',
    'moderator' => 'Moderator',
    _ => prettifySlug(role),
  };

  String _categoryLabel(Listing listing) =>
      _categoryName ?? prettifySlug(listing.category);
}

class _Section extends StatelessWidget {
  const _Section({required this.title, required this.child});

  final String title;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          title,
          style: theme.textTheme.titleSmall?.copyWith(
            fontWeight: FontWeight.w600,
          ),
        ),
        const SizedBox(height: 10),
        child,
      ],
    );
  }
}

class _DetailRow extends StatelessWidget {
  const _DetailRow({required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(
            width: 120,
            child: Text(
              label,
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.onSurfaceVariant,
              ),
            ),
          ),
          Expanded(child: Text(value, style: theme.textTheme.bodyMedium)),
        ],
      ),
    );
  }
}

class _AudienceView extends StatelessWidget {
  const _AudienceView({required this.audience});

  final ListingAudience audience;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final chips = <String>[
      if (audience.ageRange.isNotEmpty) 'Age ${audience.ageRange}',
      if (audience.country != null && audience.country!.isNotEmpty)
        audience.country!,
      if (audience.socioeconomic != null && audience.socioeconomic!.isNotEmpty)
        audience.socioeconomic!,
      ...audience.traits,
    ];
    return Wrap(
      spacing: 8,
      runSpacing: 8,
      children: [
        for (final label in chips)
          Chip(
            label: Text(label),
            labelStyle: theme.textTheme.bodySmall,
            visualDensity: VisualDensity.compact,
          ),
      ],
    );
  }
}
