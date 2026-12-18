import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../../core/api/api_exception.dart';
import '../../core/chats/chat.dart';
import '../../core/chats/chats_refresh.dart';
import '../../core/chats/chats_repository.dart';
import '../../core/offline/connection_monitor.dart';
import '../../core/offline/loaded.dart';
import '../../core/widgets/message_view.dart';
import '../../core/widgets/offline_banner.dart';

/// The signed-in user's conversations, with per-chat unread counts. Offline it
/// shows the conversations saved on the device.
class ChatsScreen extends StatefulWidget {
  const ChatsScreen({
    super.key,
    required this.repository,
    required this.refresh,
    required this.onOpenChat,
    required this.onBrowse,
  });

  final ChatsRepository repository;
  final ChatsRefresh refresh;
  final ValueChanged<String> onOpenChat;
  final VoidCallback onBrowse;

  @override
  State<ChatsScreen> createState() => _ChatsScreenState();
}

class _ChatsScreenState extends State<ChatsScreen>
    with OfflineAware<ChatsScreen> {
  Loaded<List<Chat>>? _chats;
  UnreadSummary _unread = const UnreadSummary(count: 0, byChat: {});
  bool _loading = true;
  String? _error;
  int _requestId = 0;

  @override
  void initState() {
    super.initState();
    widget.refresh.addListener(_onChatsChanged);
    _load();
  }

  @override
  void dispose() {
    widget.refresh.removeListener(_onChatsChanged);
    super.dispose();
  }

  void _onChatsChanged() {
    if (mounted) _load(silent: true);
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
      final chats = await loadOrSaved(
        connection: ConnectionScope.maybeRead(context),
        current: _chats,
        fetch: widget.repository.chats,
        saved: widget.repository.savedChats,
      );
      final current = chats.problem == null;
      UnreadSummary? unread;
      if (current) {
        try {
          unread = await widget.repository.unreadSummary();
        } on ApiException {
          // The list is still useful without badges.
        }
      } else {
        unread = await widget.repository.savedUnreadSummary();
      }
      if (current) {
        unawaited(widget.repository.saveThreads(chats.value, unread: unread));
      }
      if (!mounted || requestId != _requestId) return;
      setState(() {
        _chats = chats;
        _unread = unread ?? const UnreadSummary(count: 0, byChat: {});
        _loading = false;
        _error = null;
      });
    } on ApiException catch (error) {
      if (!mounted || requestId != _requestId) return;
      if (silent && (_chats?.value.isNotEmpty ?? false)) return;
      setState(() {
        _error = error.message;
        _loading = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Chats')),
      body: Column(
        children: [
          OfflineBanner(data: _chats),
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
        title: 'Your chats could not be loaded',
        message: _error!,
        action: FilledButton(onPressed: _load, child: const Text('Try again')),
      );
    }
    final chats = _chats?.value ?? const [];
    if (chats.isEmpty) {
      return MessageView(
        icon: Icons.forum_outlined,
        title: 'No chats yet',
        message:
            'Open a listing and message its owner to start a conversation.',
        action: OutlinedButton(
          onPressed: widget.onBrowse,
          child: const Text('Browse listings'),
        ),
      );
    }

    return RefreshIndicator(
      onRefresh: _load,
      child: ListView.separated(
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
        itemCount: chats.length,
        separatorBuilder: (context, index) => const SizedBox(height: 10),
        itemBuilder: (context, index) {
          final chat = chats[index];
          return _ChatRow(
            chat: chat,
            unread: _unread.forChat(chat.id),
            onTap: () => widget.onOpenChat(chat.id),
          );
        },
      ),
    );
  }
}

class _ChatRow extends StatelessWidget {
  const _ChatRow({
    required this.chat,
    required this.unread,
    required this.onTap,
  });

  final Chat chat;
  final int unread;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final listing = chat.listing;
    final subtitle =
        '${chat.counterpart.roleLabel} · ${listing?.title ?? 'Deleted listing'}';

    return Card(
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Row(
            children: [
              CircleAvatar(
                radius: 22,
                backgroundColor: scheme.primary,
                child: Text(
                  chat.counterpart.initials,
                  style: const TextStyle(
                    color: Colors.white,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      chat.counterpart.displayName,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: theme.textTheme.titleSmall?.copyWith(
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      subtitle,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: scheme.onSurfaceVariant,
                      ),
                    ),
                  ],
                ),
              ),
              if (unread > 0) ...[
                Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 8,
                    vertical: 3,
                  ),
                  decoration: BoxDecoration(
                    color: scheme.primary,
                    borderRadius: BorderRadius.circular(999),
                  ),
                  child: Text(
                    unread > 99 ? '99+' : '$unread',
                    key: const ValueKey('chat-unread-badge'),
                    style: theme.textTheme.labelSmall?.copyWith(
                      color: Colors.white,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
                const SizedBox(width: 4),
              ],
              Icon(Icons.chevron_right, color: scheme.onSurfaceVariant),
            ],
          ),
        ),
      ),
    );
  }
}
