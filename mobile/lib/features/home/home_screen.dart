import 'package:material_ui/material_ui.dart';

import '../../core/api/api_client.dart';
import '../../core/api/api_exception.dart';
import '../../core/auth/account.dart';
import '../../core/theme/theme_controller.dart';

/// Post-sign-in landing screen. It is deliberately a foundation screen: the
/// listings, chat, and order surfaces arrive with T4–T6 of ADY-002.
class HomeScreen extends StatefulWidget {
  const HomeScreen({
    super.key,
    required this.account,
    required this.apiBaseUrl,
    required this.api,
    required this.theme,
    required this.onSignOut,
  });

  final Account account;
  final Uri apiBaseUrl;
  final ApiClient api;
  final ThemeController theme;
  final Future<void> Function() onSignOut;

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  bool _checking = false;
  bool? _healthy;
  String? _healthError;

  Future<void> _checkApi() async {
    setState(() {
      _checking = true;
      _healthError = null;
    });
    try {
      final json = await widget.api.getJson('/health');
      if (mounted) setState(() => _healthy = json['status'] == 'ok');
    } on ApiException catch (error) {
      if (mounted) {
        setState(() {
          _healthy = false;
          _healthError = error.message;
        });
      }
    } finally {
      if (mounted) setState(() => _checking = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final account = widget.account;

    return Scaffold(
      appBar: AppBar(
        title: const Text('Adify'),
        actions: [
          IconButton(
            tooltip: 'Sign out',
            onPressed: widget.onSignOut,
            icon: const Icon(Icons.logout),
          ),
          const SizedBox(width: 8),
        ],
      ),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.fromLTRB(20, 8, 20, 32),
          children: [
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Row(
                  children: [
                    CircleAvatar(
                      radius: 26,
                      backgroundColor: theme.colorScheme.primary,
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
                            style: theme.textTheme.titleMedium?.copyWith(
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                          const SizedBox(height: 2),
                          Text(
                            account.email,
                            style: theme.textTheme.bodySmall?.copyWith(
                              color: theme.colorScheme.onSurfaceVariant,
                            ),
                          ),
                          const SizedBox(height: 8),
                          Container(
                            padding: const EdgeInsets.symmetric(
                              horizontal: 10,
                              vertical: 4,
                            ),
                            decoration: BoxDecoration(
                              color: theme.colorScheme.surfaceContainerHighest,
                              borderRadius: BorderRadius.circular(999),
                            ),
                            child: Text(
                              account.role.label,
                              style: theme.textTheme.labelSmall,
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
              'Foundation checks',
              style: theme.textTheme.titleMedium?.copyWith(
                fontWeight: FontWeight.w600,
              ),
            ),
            const SizedBox(height: 12),
            Card(
              child: Column(
                children: [
                  ListTile(
                    leading: const Icon(Icons.verified_user_outlined),
                    title: const Text('Session'),
                    subtitle: const Text(
                      'Restored from the keystore-backed refresh token',
                    ),
                    trailing: Icon(
                      Icons.check_circle,
                      color: theme.colorScheme.primary,
                    ),
                  ),
                  const Divider(height: 1),
                  ListTile(
                    leading: const Icon(Icons.dns_outlined),
                    title: const Text('API base URL'),
                    subtitle: Text(widget.apiBaseUrl.toString()),
                  ),
                  const Divider(height: 1),
                  ListTile(
                    leading: const Icon(Icons.monitor_heart_outlined),
                    title: const Text('Server health'),
                    subtitle: Text(
                      _healthError ??
                          (_healthy == null
                              ? 'Not checked yet'
                              : _healthy!
                              ? 'Reachable'
                              : 'Unexpected response'),
                    ),
                    trailing: _checking
                        ? const SizedBox(
                            width: 20,
                            height: 20,
                            child: CircularProgressIndicator(strokeWidth: 2.5),
                          )
                        : TextButton(
                            onPressed: _checkApi,
                            child: const Text('Check'),
                          ),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 24),
            Text(
              'Appearance',
              style: theme.textTheme.titleMedium?.copyWith(
                fontWeight: FontWeight.w600,
              ),
            ),
            const SizedBox(height: 12),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    ListenableBuilder(
                      listenable: widget.theme,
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
                        selected: {widget.theme.mode},
                        showSelectedIcon: false,
                        onSelectionChanged: (selection) =>
                            widget.theme.setMode(selection.first),
                      ),
                    ),
                    const SizedBox(height: 10),
                    Text(
                      'Rotation and dark mode apply to every screen; the choice survives a restart.',
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: theme.colorScheme.onSurfaceVariant,
                      ),
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 24),
            Text(
              'Next up in ADY-002',
              style: theme.textTheme.titleMedium?.copyWith(
                fontWeight: FontWeight.w600,
              ),
            ),
            const SizedBox(height: 12),
            Card(
              child: Column(
                children: const [
                  ListTile(
                    dense: true,
                    leading: Icon(Icons.storefront_outlined),
                    title: Text('T4 · Browse, search, listing detail'),
                  ),
                  ListTile(
                    dense: true,
                    leading: Icon(Icons.forum_outlined),
                    title: Text('T5 · Conversations and messages'),
                  ),
                  ListTile(
                    dense: true,
                    leading: Icon(Icons.receipt_long_outlined),
                    title: Text('T6 · Orders and acceptance pass'),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 24),
            OutlinedButton.icon(
              onPressed: widget.onSignOut,
              icon: const Icon(Icons.logout),
              label: const Text('Sign out'),
            ),
          ],
        ),
      ),
    );
  }
}
