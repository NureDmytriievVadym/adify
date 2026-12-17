import 'package:material_ui/material_ui.dart';

import '../format.dart';
import '../offline/connection_monitor.dart';
import '../offline/loaded.dart';

/// Says that the data on the screen is a copy, and how old it is. Takes no
/// space while the data is current.
class OfflineBanner extends StatelessWidget {
  const OfflineBanner({super.key, required this.data, this.note});

  final Loaded<Object?>? data;

  /// What the copy leaves out.
  final String? note;

  @override
  Widget build(BuildContext context) {
    final offline = ConnectionScope.isOfflineOf(context);
    final data = this.data;
    if (data == null) return const SizedBox.shrink();
    final problem = data.problem;
    if (!offline && problem == null) return const SizedBox.shrink();

    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final note = data.fromDevice ? this.note : null;
    return Semantics(
      container: true,
      liveRegion: true,
      child: Container(
        key: const ValueKey('offline-banner'),
        width: double.infinity,
        color: scheme.surfaceContainerHighest,
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
        child: Row(
          children: [
            Icon(
              Icons.cloud_off_outlined,
              size: 20,
              color: scheme.onSurfaceVariant,
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    offline ? 'Offline, read-only' : problem!.message,
                    style: theme.textTheme.bodySmall?.copyWith(
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  Text(
                    'Last updated ${formatUpdated(data.updatedAt)}',
                    style: theme.textTheme.bodySmall,
                  ),
                  if (note != null)
                    Text(note, style: theme.textTheme.bodySmall),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
