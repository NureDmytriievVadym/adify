import 'package:adify_mobile/core/api/api_exception.dart';
import 'package:adify_mobile/core/chats/chat.dart';
import 'package:adify_mobile/core/chats/chats_refresh.dart';
import 'package:adify_mobile/core/theme/app_theme.dart';
import 'package:adify_mobile/features/chats/chats_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../support/fakes.dart';

void main() {
  Widget harness(
    FakeChatsRepository repository,
    ChatsRefresh refresh, {
    ValueChanged<String>? onOpenChat,
    VoidCallback? onBrowse,
  }) => MaterialApp(
    theme: AppTheme.light(),
    home: ChatsScreen(
      repository: repository,
      refresh: refresh,
      onOpenChat: onOpenChat ?? (_) {},
      onBrowse: onBrowse ?? () {},
    ),
  );

  testWidgets(
    'lists conversations with counterpart, listing, and unread count',
    (tester) async {
      final repository = FakeChatsRepository(
        unreadSummary: const UnreadSummary(count: 3, byChat: {'chat-1': 3}),
      );
      await tester.pumpWidget(harness(repository, ChatsRefresh()));
      await tester.pumpAndSettle();

      expect(find.text('Digital Daily'), findsOneWidget);
      expect(
        find.text('Provider · Banner on a technology blog'),
        findsOneWidget,
      );
      expect(find.text('3'), findsOneWidget);
      expect(find.byKey(const ValueKey('chat-unread-badge')), findsOneWidget);
    },
  );

  testWidgets('opens the tapped conversation', (tester) async {
    String? opened;
    await tester.pumpWidget(
      harness(
        FakeChatsRepository(),
        ChatsRefresh(),
        onOpenChat: (id) => opened = id,
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.text('Digital Daily'));
    await tester.pump();

    expect(opened, 'chat-1');
  });

  testWidgets('shows the empty state and offers browsing', (tester) async {
    var browsed = false;
    await tester.pumpWidget(
      harness(
        FakeChatsRepository(chatList: []),
        ChatsRefresh(),
        onBrowse: () => browsed = true,
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('No chats yet'), findsOneWidget);
    await tester.tap(find.text('Browse listings'));
    await tester.pump();
    expect(browsed, isTrue);
  });

  testWidgets('shows an error and retries', (tester) async {
    final repository = FakeChatsRepository(
      error: const ApiException(message: 'Cannot reach the Adify server.'),
    );
    await tester.pumpWidget(harness(repository, ChatsRefresh()));
    await tester.pumpAndSettle();

    expect(find.text('Your chats could not be loaded'), findsOneWidget);

    repository.error = null;
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();

    expect(find.text('Digital Daily'), findsOneWidget);
  });

  testWidgets('reloads when chats change elsewhere', (tester) async {
    final repository = FakeChatsRepository();
    final refresh = ChatsRefresh();
    await tester.pumpWidget(harness(repository, refresh));
    await tester.pumpAndSettle();
    expect(repository.chatsCalls, 1);

    refresh.ping();
    await tester.pumpAndSettle();

    expect(repository.chatsCalls, 2);
  });
}
