import 'package:material_ui/material_ui.dart';

import '../../core/api/api_client.dart';
import '../../core/auth/account.dart';
import '../../core/listings/listings_repository.dart';
import '../../core/theme/theme_controller.dart';
import '../listings/listings_screen.dart';
import '../profile/profile_screen.dart';

/// The signed-in frame: marketplace and account tabs. Chats and orders add
/// their own destinations when those tasks land.
class HomeShell extends StatefulWidget {
  const HomeShell({
    super.key,
    required this.account,
    required this.api,
    required this.apiBaseUrl,
    required this.repository,
    required this.theme,
    required this.onSignOut,
    required this.onOpenListing,
  });

  final Account account;
  final ApiClient api;
  final Uri apiBaseUrl;
  final ListingsRepository repository;
  final ThemeController theme;
  final Future<void> Function() onSignOut;
  final ValueChanged<String> onOpenListing;

  @override
  State<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<HomeShell> {
  int _index = 0;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: IndexedStack(
        index: _index,
        children: [
          ListingsScreen(
            repository: widget.repository,
            onOpenListing: (listing) => widget.onOpenListing(listing.id),
          ),
          ProfileScreen(
            account: widget.account,
            api: widget.api,
            apiBaseUrl: widget.apiBaseUrl,
            theme: widget.theme,
            onSignOut: widget.onSignOut,
          ),
        ],
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _index,
        onDestinationSelected: (index) => setState(() => _index = index),
        destinations: const [
          NavigationDestination(
            icon: Icon(Icons.storefront_outlined),
            selectedIcon: Icon(Icons.storefront),
            label: 'Browse',
          ),
          NavigationDestination(
            icon: Icon(Icons.person_outline),
            selectedIcon: Icon(Icons.person),
            label: 'Profile',
          ),
        ],
      ),
    );
  }
}
