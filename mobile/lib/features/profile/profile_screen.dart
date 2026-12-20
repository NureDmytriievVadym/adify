import 'package:material_ui/material_ui.dart';

import '../../core/auth/account.dart';
import '../../core/push/push_controller.dart';
import '../../core/theme/theme_controller.dart';

/// The signed-in account, notifications, and appearance settings.
class ProfileScreen extends StatelessWidget {
  const ProfileScreen({
    super.key,
    required this.account,
    required this.theme,
    this.push,
    required this.onSignOut,
  });

  final Account account;
  final ThemeController theme;

  /// Push notifications (ADY-060); `null` reads as not available.
  final PushController? push;
  final Future<void> Function() onSignOut;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final textTheme = Theme.of(context).textTheme;

    return Scaffold(
      appBar: AppBar(title: const Text('Profile')),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(20, 8, 20, 32),
        children: [
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Row(
                children: [
                  CircleAvatar(
                    radius: 26,
                    backgroundColor: scheme.primary,
                    child: Text(
                      account.initials,
                      style: const TextStyle(
                        color: Colors.white,
                        fontWeight: FontWeight.w700,
                        fontSize: 18,
                      ),
                    ),
                  ),
                  const SizedBox(width: 16),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          account.displayName,
                          style: textTheme.titleMedium?.copyWith(
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                        const SizedBox(height: 2),
                        Text(
                          account.email,
                          style: textTheme.bodySmall?.copyWith(
                            color: scheme.onSurfaceVariant,
                          ),
                        ),
                        const SizedBox(height: 8),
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
                            account.role.label,
                            style: textTheme.labelSmall,
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 24),
          Text(
            'Notifications',
            style: textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w600),
          ),
          const SizedBox(height: 12),
          _NotificationsCard(push: push),
          const SizedBox(height: 24),
          Text(
            'Appearance',
            style: textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w600),
          ),
          const SizedBox(height: 12),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  ListenableBuilder(
                    listenable: theme,
                    builder: (context, _) => SegmentedButton<ThemeMode>(
                      segments: const [
                        ButtonSegment(
                          value: ThemeMode.system,
                          label: Text('System'),
                        ),
                        ButtonSegment(
                          value: ThemeMode.light,
                          label: Text('Light'),
                        ),
                        ButtonSegment(
                          value: ThemeMode.dark,
                          label: Text('Dark'),
                        ),
                      ],
                      selected: {theme.mode},
                      showSelectedIcon: false,
                      onSelectionChanged: (selection) =>
                          theme.setMode(selection.first),
                    ),
                  ),
                  const SizedBox(height: 10),
                  Text(
                    'Rotation and dark mode apply to every screen; the choice survives a restart.',
                    style: textTheme.bodySmall?.copyWith(
                      color: scheme.onSurfaceVariant,
                    ),
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 24),
          OutlinedButton.icon(
            onPressed: onSignOut,
            icon: const Icon(Icons.logout),
            label: const Text('Sign out'),
          ),
        ],
      ),
    );
  }
}

/// Whether push notifications reach this device, and the way to turn them on
/// (ADY-060). Denying the permission leaves the app fully usable, which the
/// card says.
class _NotificationsCard extends StatelessWidget {
  const _NotificationsCard({required this.push});

  final PushController? push;

  @override
  Widget build(BuildContext context) {
    final push = this.push;
    if (push == null) return _content(context, PushStatus.unavailable, null);
    return ListenableBuilder(
      listenable: push,
      builder: (context, _) => _content(context, push.status, push),
    );
  }

  Widget _content(
    BuildContext context,
    PushStatus status,
    PushController? push,
  ) {
    final scheme = Theme.of(context).colorScheme;
    final textTheme = Theme.of(context).textTheme;
    final (icon, label, hint) = switch (status) {
      PushStatus.checking => (Icons.notifications_none, 'Checking…', null),
      PushStatus.on => (
        Icons.notifications_active_outlined,
        'On',
        'New chat messages, order changes, price proposals, disputes, and '
            'evidence deadlines arrive as notifications. Each kind can be '
            'turned off in settings.',
      ),
      PushStatus.off => (
        Icons.notifications_off_outlined,
        'Off',
        'Chats and orders keep working without notifications: you see new '
            'messages and order changes when you open them. To get '
            'notifications, allow them for Adify in settings.',
      ),
      PushStatus.unavailable => (
        Icons.notifications_paused_outlined,
        'Not available in this build',
        'This version of Adify was built without push notifications. Chats '
            'and orders keep working: you see new messages and order changes '
            'when you open them.',
      ),
    };
    final canOpenSettings =
        push != null && (status == PushStatus.on || status == PushStatus.off);

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(icon, color: scheme.onSurfaceVariant),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text('Push notifications', style: textTheme.bodyLarge),
                      const SizedBox(height: 2),
                      Text(
                        label,
                        key: const ValueKey('notifications-status'),
                        style: textTheme.labelLarge?.copyWith(
                          color: status == PushStatus.on
                              ? scheme.primary
                              : scheme.onSurfaceVariant,
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ),
            if (hint != null) ...[
              const SizedBox(height: 10),
              Text(
                hint,
                key: const ValueKey('notifications-hint'),
                style: textTheme.bodySmall?.copyWith(
                  color: scheme.onSurfaceVariant,
                ),
              ),
            ],
            if (canOpenSettings) ...[
              const SizedBox(height: 8),
              Align(
                alignment: AlignmentDirectional.centerStart,
                child: TextButton.icon(
                  key: const ValueKey('notifications-open-settings'),
                  onPressed: push.openSettings,
                  icon: const Icon(Icons.settings_outlined),
                  label: const Text('Open settings'),
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}
