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

/// The signed-in user's orders as customer or provider. Offline it shows the
/// active orders saved on the device.
class OrdersScreen extends StatefulWidget {
  const OrdersScreen({
    super.key,
    required this.repository,
    required this.onOpenOrder,
  });

  final OrdersRepository repository;
  final ValueChanged<String> onOpenOrder;

  @override
  State<OrdersScreen> createState() => _OrdersScreenState();
}

class _OrdersScreenState extends State<OrdersScreen>
    with OfflineAware<OrdersScreen> {
  Loaded<List<Order>>? _orders;
  bool _loading = true;
  String? _error;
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
      final orders = await loadOrSaved(
        connection: ConnectionScope.maybeRead(context),
        current: _orders,
        fetch: widget.repository.myOrders,
        saved: widget.repository.savedOrders,
      );
      if (!mounted || requestId != _requestId) return;
      setState(() {
        _orders = orders;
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
      appBar: AppBar(title: const Text('Orders')),
      body: Column(
        children: [
          OfflineBanner(
            data: _orders,
            note: 'Only active orders are kept on this device.',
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
        title: 'Your orders could not be loaded',
        message: _error!,
        action: FilledButton(onPressed: _load, child: const Text('Try again')),
      );
    }
    final orders = _orders?.value ?? const [];
    if (orders.isEmpty && (_orders?.fromDevice ?? false)) {
      return MessageView(
        icon: Icons.receipt_long_outlined,
        title: 'No active orders',
        message: 'Finished orders are shown when you are online.',
        action: OutlinedButton(onPressed: _load, child: const Text('Refresh')),
      );
    }
    if (orders.isEmpty) {
      return MessageView(
        icon: Icons.receipt_long_outlined,
        title: 'No orders yet',
        message: 'When you agree on the details in a chat, the listing owner can create an order there.',
        action: OutlinedButton(onPressed: _load, child: const Text('Refresh')),
      );
    }

    return RefreshIndicator(
      onRefresh: _load,
      child: ListView.separated(
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
        itemCount: orders.length,
        separatorBuilder: (context, index) => const SizedBox(height: 10),
        itemBuilder: (context, index) {
          final order = orders[index];
          return _OrderCard(
            order: order,
            onTap: () => widget.onOpenOrder(order.id),
          );
        },
      ),
    );
  }
}

class _OrderCard extends StatelessWidget {
  const _OrderCard({required this.order, required this.onTap});

  final Order order;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final deadline = order.deadline;

    return Card(
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  OrderStatusBadge(status: order.status),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      order.listing.title,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: scheme.onSurfaceVariant,
                      ),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 10),
              Text(
                order.details,
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: theme.textTheme.bodyMedium?.copyWith(height: 1.35),
              ),
              const SizedBox(height: 12),
              Row(
                children: [
                  Icon(
                    Icons.event_outlined,
                    size: 16,
                    color: scheme.onSurfaceVariant,
                  ),
                  const SizedBox(width: 6),
                  Expanded(
                    child: Text(
                      deadline == null
                          ? 'No deadline'
                          : 'Deadline ${formatDay(deadline)}',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: scheme.onSurfaceVariant,
                      ),
                    ),
                  ),
                  const SizedBox(width: 8),
                  Text(
                    formatUah(order.priceUah),
                    style: theme.textTheme.titleSmall?.copyWith(
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  const SizedBox(width: 2),
                  Icon(Icons.chevron_right, color: scheme.onSurfaceVariant),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}
