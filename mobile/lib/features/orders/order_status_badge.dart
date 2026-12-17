import 'package:material_ui/material_ui.dart';

import '../../core/orders/order.dart';

/// Colour-coded order state label shared by the list and detail screens.
class OrderStatusBadge extends StatelessWidget {
  const OrderStatusBadge({super.key, required this.status});

  final OrderStatus status;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final (background, foreground) = switch (status) {
      OrderStatus.done => (scheme.primaryContainer, scheme.onPrimaryContainer),
      OrderStatus.inProgress || OrderStatus.inReview => (
        scheme.secondaryContainer,
        scheme.onSecondaryContainer,
      ),
      OrderStatus.awaitingPayment || OrderStatus.paid => (
        scheme.tertiaryContainer,
        scheme.onTertiaryContainer,
      ),
      OrderStatus.disputed => (scheme.errorContainer, scheme.onErrorContainer),
      OrderStatus.canceled || OrderStatus.rejected => (
        scheme.surfaceContainerHighest,
        scheme.onSurfaceVariant,
      ),
    };

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        color: background,
        borderRadius: BorderRadius.circular(999),
      ),
      child: Text(
        status.label,
        style: theme.textTheme.labelSmall?.copyWith(
          color: foreground,
          fontWeight: FontWeight.w600,
        ),
      ),
    );
  }
}
