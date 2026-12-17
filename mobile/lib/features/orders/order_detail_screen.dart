import 'package:material_ui/material_ui.dart';

import '../../core/api/api_exception.dart';
import '../../core/format.dart';
import '../../core/offline/connection_monitor.dart';
import '../../core/offline/loaded.dart';
import '../../core/orders/order.dart';
import '../../core/orders/orders_repository.dart';
import '../../core/widgets/message_view.dart';
import '../../core/widgets/offline_banner.dart';
import 'order_status_badge.dart';

/// One order with its terms, participants, timeline, and agreed stages.
class OrderDetailScreen extends StatefulWidget {
  const OrderDetailScreen({
    super.key,
    required this.orderId,
    required this.repository,
    this.onOpenChat,
  });

  final String orderId;
  final OrdersRepository repository;

  /// Opens the conversation this order was created in.
  final ValueChanged<String>? onOpenChat;

  @override
  State<OrderDetailScreen> createState() => _OrderDetailScreenState();
}

class _OrderDetailScreenState extends State<OrderDetailScreen>
    with OfflineAware<OrderDetailScreen> {
  Loaded<Order>? _order;
  String? _error;
  bool _loading = true;
  int _requestId = 0;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void onReconnected() => _load(silent: true);

  Future<void> _load({bool silent = false}) async {
    final requestId = ++_requestId;
    if (!silent) {
      setState(() {
        _loading = true;
        _error = null;
      });
    }
    try {
      final order = await loadOrSaved(
        connection: ConnectionScope.maybeRead(context),
        current: _order,
        fetch: () => widget.repository.byId(widget.orderId),
        saved: () => widget.repository.savedOrder(widget.orderId),
      );
      if (!mounted || requestId != _requestId) return;
      setState(() {
        _order = order;
        _loading = false;
        _error = null;
      });
    } on ApiException catch (error) {
      if (!mounted || requestId != _requestId) return;
      setState(() {
        _error = error.message;
        _loading = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Order')),
      body: Column(
        children: [
          OfflineBanner(data: _order),
          Expanded(child: _buildBody()),
        ],
      ),
    );
  }

  Widget _buildBody() {
    if (_loading) {
      return const Center(child: CircularProgressIndicator());
    }
    final order = _order?.value;
    if (_error != null || order == null) {
      return MessageView(
        icon: Icons.receipt_long_outlined,
        title: 'This order is not available',
        message: _error ?? 'It may have been removed.',
        action: FilledButton(onPressed: _load, child: const Text('Try again')),
      );
    }

    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final chatId = order.chatId;
    final onOpenChat = widget.onOpenChat;

    return RefreshIndicator(
      onRefresh: _load,
      child: ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.fromLTRB(20, 12, 20, 32),
        children: [
          Wrap(
            spacing: 8,
            runSpacing: 4,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              OrderStatusBadge(status: order.status),
              if (order.isListingOwner)
                Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 10,
                    vertical: 4,
                  ),
                  decoration: BoxDecoration(
                    color: scheme.surfaceContainerHighest,
                    borderRadius: BorderRadius.circular(999),
                  ),
                  child: Text(
                    'Your listing',
                    style: theme.textTheme.labelSmall,
                  ),
                ),
            ],
          ),
          const SizedBox(height: 12),
          Text(
            order.listing.title,
            style: theme.textTheme.headlineSmall?.copyWith(
              fontWeight: FontWeight.w700,
              height: 1.2,
            ),
          ),
          const SizedBox(height: 12),
          Text(
            order.details,
            style: theme.textTheme.bodyMedium?.copyWith(height: 1.5),
          ),
          const SizedBox(height: 20),
          Row(
            crossAxisAlignment: CrossAxisAlignment.end,
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'Price',
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: scheme.onSurfaceVariant,
                      ),
                    ),
                    Text(
                      formatUah(order.priceUah),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: theme.textTheme.headlineSmall?.copyWith(
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ],
                ),
              ),
              if (order.amountDueUah != null) ...[
                const SizedBox(width: 12),
                Column(
                  crossAxisAlignment: CrossAxisAlignment.end,
                  children: [
                    Text(
                      'Due now',
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: scheme.onSurfaceVariant,
                      ),
                    ),
                    Text(
                      formatUah(order.amountDueUah!),
                      style: theme.textTheme.titleMedium?.copyWith(
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ],
                ),
              ],
            ],
          ),
          const SizedBox(height: 24),
          _Section(
            title: 'Parties',
            child: Card(
              child: Column(
                children: [
                  _PartyRow(label: 'Customer', party: order.customer),
                  const Divider(height: 1),
                  _PartyRow(label: 'Provider', party: order.provider),
                ],
              ),
            ),
          ),
          const SizedBox(height: 24),
          _Section(
            title: 'Timeline',
            child: Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  children: [
                    _InfoRow(
                      label: 'Deadline',
                      value: order.deadline == null
                          ? 'No deadline'
                          : formatDay(order.deadline!),
                    ),
                    _InfoRow(
                      label: 'Created',
                      value: formatDay(order.createdAt.toLocal()),
                    ),
                    if (order.paidAt != null)
                      _InfoRow(
                        label: 'Paid',
                        value: formatDay(order.paidAt!.toLocal()),
                      ),
                    if (order.workStartedAt != null)
                      _InfoRow(
                        label: 'Work started',
                        value: formatDay(order.workStartedAt!.toLocal()),
                      ),
                    if (order.completedAt != null)
                      _InfoRow(
                        label: 'Completed',
                        value: formatDay(order.completedAt!.toLocal()),
                      ),
                    if (order.canceledAt != null)
                      _InfoRow(
                        label: 'Canceled',
                        value: formatDay(order.canceledAt!.toLocal()),
                      ),
                  ],
                ),
              ),
            ),
          ),
          const SizedBox(height: 24),
          Row(
            children: [
              Text(
                'Stages',
                style: theme.textTheme.titleSmall?.copyWith(
                  fontWeight: FontWeight.w600,
                ),
              ),
              const Spacer(),
              if (order.stages.isNotEmpty)
                Text(
                  '${order.completedStages} of ${order.stages.length} completed',
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: scheme.onSurfaceVariant,
                  ),
                ),
            ],
          ),
          const SizedBox(height: 10),
          if (order.stages.isEmpty)
            Text(
              'No stages were agreed for this order.',
              style: theme.textTheme.bodySmall?.copyWith(
                color: scheme.onSurfaceVariant,
              ),
            )
          else
            Card(
              child: Padding(
                padding: const EdgeInsets.symmetric(
                  horizontal: 16,
                  vertical: 10,
                ),
                child: Column(
                  children: [
                    for (var i = 0; i < order.stages.length; i++) ...[
                      if (i > 0) const Divider(height: 1),
                      _StageTile(stage: order.stages[i]),
                    ],
                  ],
                ),
              ),
            ),
          if (chatId != null && onOpenChat != null) ...[
            const SizedBox(height: 24),
            FilledButton.icon(
              key: const ValueKey('open-order-chat'),
              onPressed: () => onOpenChat(chatId),
              icon: const Icon(Icons.chat_bubble_outline),
              label: const Text('Open chat'),
            ),
          ],
        ],
      ),
    );
  }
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

class _PartyRow extends StatelessWidget {
  const _PartyRow({required this.label, required this.party});

  final String label;
  final OrderParty party;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    return ListTile(
      contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
      leading: CircleAvatar(
        backgroundColor: scheme.primary,
        child: Text(
          party.initials,
          style: const TextStyle(
            color: Colors.white,
            fontWeight: FontWeight.w700,
          ),
        ),
      ),
      title: Text(
        party.displayName,
        style: theme.textTheme.bodyLarge?.copyWith(fontWeight: FontWeight.w600),
      ),
      subtitle: Text(label),
    );
  }
}

class _InfoRow extends StatelessWidget {
  const _InfoRow({required this.label, required this.value});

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
            width: 110,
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

class _StageTile extends StatelessWidget {
  const _StageTile({required this.stage});

  final OrderStage stage;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final completed = stage.isCompleted;

    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 8),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(
            completed ? Icons.check_circle : Icons.radio_button_unchecked,
            size: 22,
            color: completed ? scheme.primary : scheme.onSurfaceVariant,
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  stage.title,
                  style: theme.textTheme.bodyMedium?.copyWith(
                    fontWeight: FontWeight.w600,
                  ),
                ),
                if (stage.deadline != null)
                  Text(
                    'Deadline ${formatDay(stage.deadline!)}',
                    style: theme.textTheme.bodySmall?.copyWith(
                      color: scheme.onSurfaceVariant,
                    ),
                  ),
                if (stage.completedAt != null)
                  Text(
                    'Completed ${formatDay(stage.completedAt!.toLocal())}',
                    style: theme.textTheme.bodySmall?.copyWith(
                      color: scheme.onSurfaceVariant,
                    ),
                  ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
