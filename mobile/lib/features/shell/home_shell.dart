import 'package:material_ui/material_ui.dart';

import '../../core/api/api_client.dart';
import '../../core/auth/account.dart';
import '../../core/chats/chats_refresh.dart';
import '../../core/chats/chats_repository.dart';
import '../../core/listings/listings_repository.dart';
import '../../core/orders/orders_repository.dart';
import '../../core/theme/theme_controller.dart';
import '../chats/chats_screen.dart';
import '../listings/listings_screen.dart';
import '../orders/orders_screen.dart';
import '../profile/profile_screen.dart';

/// The signed-in frame: marketplace, chats, orders, and account tabs.
class HomeShell extends StatefulWidget {
  const HomeShell({
    super.key,
    required this.account,
    required this.api,
    required this.apiBaseUrl,
    required this.repository,
    required this.chats,
    required this.chatsRefresh,
    required this.orders,
    required this.theme,
    required this.onSignOut,
    required this.onOpenListing,
    required this.onOpenChat,
    required this.onOpenOrder,
  });

  final Account account;
  final ApiClient api;
  final Uri apiBaseUrl;
  final ListingsRepository repository;
  final ChatsRepository chats;
  final ChatsRefresh chatsRefresh;
  final OrdersRepository orders;
  final ThemeController theme;
  final Future<void> Function() onSignOut;
  final ValueChanged<String> onOpenListing;
  final ValueChanged<String> onOpenChat;
  final ValueChanged<String> onOpenOrder;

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
          ChatsScreen(
            repository: widget.chats,
            refresh: widget.chatsRefresh,
            onOpenChat: widget.onOpenChat,
            onBrowse: () => setState(() => _index = 0),
          ),
          OrdersScreen(
            repository: widget.orders,
            onOpenOrder: widget.onOpenOrder,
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
            icon: Icon(Icons.chat_bubble_outline),
            selectedIcon: Icon(Icons.chat_bubble),
            label: 'Chats',
          ),
          NavigationDestination(
            icon: Icon(Icons.receipt_long_outlined),
            selectedIcon: Icon(Icons.receipt_long),
            label: 'Orders',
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
