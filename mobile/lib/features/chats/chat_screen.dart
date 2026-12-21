import 'dart:typed_data';

import 'package:material_ui/material_ui.dart';

import '../../core/api/api_exception.dart';
import '../../core/chats/chat.dart';
import '../../core/chats/chats_refresh.dart';
import '../../core/chats/chats_repository.dart';
import '../../core/format.dart';
import '../../core/offline/connection_monitor.dart';
import '../../core/offline/loaded.dart';
import '../../core/widgets/message_view.dart';
import '../../core/widgets/offline_banner.dart';
import 'attachment_viewer_screen.dart';
import 'attachments.dart';

typedef PickAttachments = Future<List<OutgoingAttachment>> Function({
  required int remaining,
});

typedef OpenAttachment = Future<void> Function({
  required String filename,
  required String contentType,
  required Uint8List bytes,
});

/// One conversation: message history, read receipts, composer, and attachments.
/// Offline it shows the saved messages and sends nothing.
class ChatScreen extends StatefulWidget {
  const ChatScreen({
    super.key,
    required this.chatId,
    required this.viewerId,
    required this.repository,
    required this.refresh,
    this.pickAttachments = pickChatAttachments,
    this.openAttachment = openDownloadedAttachment,
    this.onHome,
  });

  static const int maxAttachments = 5;
  static const int maxAttachmentBytes = 10 * 1024 * 1024;
  static const int maxTextLength = 4000;

  final String chatId;
  final String viewerId;
  final ChatsRepository repository;
  final ChatsRefresh refresh;
  final PickAttachments pickAttachments;
  final OpenAttachment openAttachment;

  /// The way out when no screen is below this one, as after a link (ADY-063).
  final VoidCallback? onHome;

  @override
  State<ChatScreen> createState() => _ChatScreenState();
}

class _ChatScreenState extends State<ChatScreen> with OfflineAware<ChatScreen> {
  final _text = TextEditingController();
  final _scroll = ScrollController();

  Loaded<ChatThread>? _thread;
  List<OutgoingAttachment> _outgoing = const [];
  bool _loading = true;
  bool _sending = false;
  String? _error;
  String? _composerError;

  /// Whether [_composerError] goes away by itself when the app is online.
  bool _composerErrorIsOffline = false;
  String? _openingAttachmentId;
  int _requestId = 0;
  late final AppLifecycleListener _lifecycle;

  /// Whether messages may have come in while another screen covered this one.
  bool _missedMessages = false;

  @override
  void initState() {
    super.initState();
    _lifecycle = AppLifecycleListener(onResume: _catchUp);
    _text.addListener(_onTextChanged);
    widget.refresh.addOpenChat(_takeMessage);
    _load();
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    // Also runs when the screen above this one closes.
    if (_isOnTop && _missedMessages) _catchUp();
  }

  @override
  void dispose() {
    _lifecycle.dispose();
    widget.refresh.removeOpenChat(_takeMessage);
    _text.removeListener(_onTextChanged);
    _text.dispose();
    _scroll.dispose();
    super.dispose();
  }

  void _onTextChanged() {
    if (mounted) setState(() {});
  }

  List<ChatMessage> get _messages => _thread?.value.messages ?? const [];

  void _setMessages(List<ChatMessage> messages) {
    final thread = _thread;
    if (thread == null) return;
    _thread = thread.withValue(
      ChatThread(chat: thread.value.chat, messages: messages),
    );
  }

  void _setComposerError(String message, {bool offline = false}) {
    setState(() {
      _composerError = message;
      _composerErrorIsOffline = offline;
    });
  }

  @override
  void onReconnected() {
    if (_composerErrorIsOffline) _composerError = null;
    _load(silent: true);
  }

  /// No other screen covers this one.
  bool get _isOnTop => ModalRoute.of(context)?.isCurrent ?? true;

  /// Loads what came in while Adify was in the background or this screen was
  /// covered (ADY-060). A covered chat waits until it is visible: loading marks
  /// messages as read, and the user has not seen them.
  void _catchUp() {
    _missedMessages = !_isOnTop;
    if (!_missedMessages) _load(silent: true);
  }

  /// Loads a message pushed for this chat, if the user is looking at it. A
  /// tapped push may come just before Adify is in front; an untapped one then
  /// stays a notification, and [_catchUp] loads its message on return.
  bool _takeMessage(String chatId, {required bool tapped}) {
    if (!mounted || chatId != widget.chatId) return false;
    final lifecycle = WidgetsBinding.instance.lifecycleState;
    final inFront = lifecycle == null || lifecycle == AppLifecycleState.resumed;
    if (!tapped && !inFront) return false;
    _catchUp();
    return !_missedMessages;
  }

  Future<void> _load({bool silent = false}) async {
    final requestId = ++_requestId;
    if (!silent) {
      setState(() {
        _loading = true;
        _error = null;
      });
    }
    try {
      final thread = await loadOrSaved(
        connection: ConnectionScope.maybeRead(context),
        current: _thread,
        fetch: () => widget.repository.thread(widget.chatId),
        saved: () => widget.repository.savedThread(widget.chatId),
      );
      if (!mounted || requestId != _requestId) return;
      final before = _messages.length;
      setState(() {
        _thread = thread;
        _loading = false;
        _error = null;
      });
      // A sync in the background must not move what the user is reading.
      if (!silent || thread.value.messages.length > before) _scrollToEnd();
      if (thread.problem == null) await _markUnread();
    } on ApiException catch (error) {
      if (!mounted || requestId != _requestId) return;
      setState(() {
        _error = error.message;
        _loading = false;
      });
    }
  }

  /// Marks the unread incoming messages shown on screen as read (FR-028 flow).
  Future<void> _markUnread() async {
    final ids = [
      for (final message in _messages)
        if (message.unread) message.id,
    ].take(200).toList();
    if (ids.isEmpty) return;
    try {
      await widget.repository.markRead(widget.chatId, ids);
      if (!mounted) return;
      final marked = ids.toSet();
      setState(
        () => _setMessages([
          for (final message in _messages)
            marked.contains(message.id)
                ? message.copyWith(unread: false)
                : message,
        ]),
      );
      widget.refresh.ping();
    } on ApiException {
      // The next refresh tries again.
    }
  }

  void _scrollToEnd() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || !_scroll.hasClients) return;
      _scroll.jumpTo(_scroll.position.maxScrollExtent);
    });
  }

  Future<void> _send() async {
    if (_sending) return;
    final text = _text.text.trim();
    if (text.isEmpty && _outgoing.isEmpty) return;
    if (isOffline) {
      _setComposerError(_notSent, offline: true);
      return;
    }
    if (text.length > ChatScreen.maxTextLength) {
      _setComposerError('Use up to ${ChatScreen.maxTextLength} characters.');
      return;
    }

    setState(() {
      _sending = true;
      _composerError = null;
    });

    try {
      final message = _outgoing.isEmpty
          ? await widget.repository.sendText(widget.chatId, text)
          : await widget.repository.sendWithAttachments(
              widget.chatId,
              text: text,
              files: List.of(_outgoing),
            );
      if (!mounted) return;
      setState(() {
        _setMessages([
          // A sync that ran meanwhile may have brought the message already.
          for (final other in _messages)
            if (other.id != message.id) other,
          message,
        ]);
        _outgoing = const [];
        _sending = false;
      });
      _text.clear();
      widget.refresh.ping();
      _scrollToEnd();
    } on ApiException catch (error) {
      if (!mounted) return;
      setState(() => _sending = false);
      if (error.isNoConnection) {
        _setComposerError(_notSent, offline: true);
      } else {
        _setComposerError(error.message);
      }
    }
  }

  Future<void> _pickAttachments() async {
    if (_sending) return;
    if (isOffline) {
      _setComposerError(
        'No connection. Attach files when you are online.',
        offline: true,
      );
      return;
    }
    final remaining = ChatScreen.maxAttachments - _outgoing.length;
    if (remaining <= 0) {
      _setComposerError('Attach at most ${ChatScreen.maxAttachments} files.');
      return;
    }

    List<OutgoingAttachment> picked;
    try {
      picked = await widget.pickAttachments(remaining: remaining);
    } catch (_) {
      if (mounted) {
        _setComposerError('Could not open the file picker.');
      }
      return;
    }
    if (!mounted || picked.isEmpty) return;

    for (final file in picked) {
      if (file.bytes.isEmpty) {
        _setComposerError('${file.filename}: this file is empty.');
        return;
      }
      if (file.bytes.length > ChatScreen.maxAttachmentBytes) {
        _setComposerError('${file.filename}: maximum size is 10 MB.');
        return;
      }
    }
    if (_outgoing.length + picked.length > ChatScreen.maxAttachments) {
      _setComposerError('Attach at most ${ChatScreen.maxAttachments} files.');
      return;
    }
    setState(() {
      _outgoing = [..._outgoing, ...picked];
      _composerError = null;
    });
  }

  Future<void> _openAttachment(ChatAttachment attachment) async {
    if (_openingAttachmentId != null) return;
    if (isOffline) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('No connection. Files are not kept on this device.'),
        ),
      );
      return;
    }
    setState(() => _openingAttachmentId = attachment.id);
    try {
      final bytes = await widget.repository.attachmentBytes(
        widget.chatId,
        attachment.id,
      );
      if (!mounted) return;
      if (attachment.isImage) {
        await Navigator.of(context).push(
          MaterialPageRoute<void>(
            builder: (context) => AttachmentViewerScreen(
              title: attachment.filename,
              bytes: bytes,
            ),
          ),
        );
      } else {
        await widget.openAttachment(
          filename: attachment.filename,
          contentType: attachment.contentType,
          bytes: bytes,
        );
      }
    } on ApiException catch (error) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(error.message)));
      }
    } catch (_) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('This attachment could not be opened.')),
        );
      }
    } finally {
      if (mounted) setState(() => _openingAttachmentId = null);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final chat = _thread?.value.chat;

    return Scaffold(
      appBar: AppBar(
        leading: widget.onHome == null || Navigator.of(context).canPop()
            ? null
            : IconButton(
                tooltip: 'Home',
                onPressed: widget.onHome,
                icon: const Icon(Icons.home_outlined),
              ),
        title: chat == null
            ? const Text('Chat')
            : Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    chat.counterpart.displayName,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: theme.textTheme.titleMedium?.copyWith(
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  Text(
                    chat.listing?.title ?? 'Deleted listing',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: theme.textTheme.bodySmall?.copyWith(
                      color: theme.colorScheme.onSurfaceVariant,
                    ),
                  ),
                ],
              ),
      ),
      body: Column(
        children: [
          OfflineBanner(data: _thread),
          Expanded(child: _buildMessages()),
          if (_composerError != null)
            Container(
              width: double.infinity,
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
              child: Text(
                _composerError!,
                key: const ValueKey('chat-error'),
                style: TextStyle(color: theme.colorScheme.error),
              ),
            ),
          _buildComposer(theme),
        ],
      ),
    );
  }

  Widget _buildMessages() {
    if (_loading) {
      return const Center(child: CircularProgressIndicator());
    }
    if (_error != null) {
      return MessageView(
        icon: Icons.cloud_off_outlined,
        title: 'This chat could not be loaded',
        message: _error!,
        action: FilledButton(onPressed: _load, child: const Text('Try again')),
      );
    }
    if (_messages.isEmpty) {
      final name =
          _thread?.value.chat.counterpart.displayName ??
          'the other participant';
      return RefreshIndicator(
        onRefresh: _load,
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          children: [
            const SizedBox(height: 80),
            MessageView(
              icon: Icons.forum_outlined,
              title: 'No messages yet',
              message: 'Write the first message to $name.',
            ),
          ],
        ),
      );
    }

    return RefreshIndicator(
      onRefresh: _load,
      child: ListView.builder(
        controller: _scroll,
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.fromLTRB(12, 12, 12, 12),
        itemCount: _messages.length,
        itemBuilder: (context, index) {
          final message = _messages[index];
          final showDay =
              index == 0 ||
              !_sameDay(
                _messages[index - 1].createdAt.toLocal(),
                message.createdAt.toLocal(),
              );
          return Column(
            children: [
              if (showDay)
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: 8),
                  child: Text(
                    formatDay(message.createdAt.toLocal()),
                    style: Theme.of(context).textTheme.labelSmall?.copyWith(
                      color: Theme.of(context).colorScheme.onSurfaceVariant,
                    ),
                  ),
                ),
              _MessageBubble(
                message: message,
                own: message.authorId == widget.viewerId,
                openingAttachmentId: _openingAttachmentId,
                onOpenAttachment: _openAttachment,
              ),
            ],
          );
        },
      ),
    );
  }

  Widget _buildComposer(ThemeData theme) {
    final scheme = theme.colorScheme;
    final canSend =
        !_sending && (_text.text.trim().isNotEmpty || _outgoing.isNotEmpty);

    return Container(
      decoration: BoxDecoration(
        color: scheme.surface,
        border: Border(top: BorderSide(color: scheme.outlineVariant)),
      ),
      child: SafeArea(
        top: false,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(8, 8, 8, 8),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              if (_outgoing.isNotEmpty)
                SizedBox(
                  height: 44,
                  child: ListView.separated(
                    scrollDirection: Axis.horizontal,
                    padding: const EdgeInsets.symmetric(horizontal: 8),
                    itemCount: _outgoing.length,
                    separatorBuilder: (context, index) =>
                        const SizedBox(width: 8),
                    itemBuilder: (context, index) {
                      final file = _outgoing[index];
                      return InputChip(
                        label: ConstrainedBox(
                          constraints: const BoxConstraints(maxWidth: 160),
                          child: Text(
                            file.filename,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                        onDeleted: _sending
                            ? null
                            : () => setState(
                                () => _outgoing = [
                                  for (var i = 0; i < _outgoing.length; i++)
                                    if (i != index) _outgoing[i],
                                ],
                              ),
                        deleteButtonTooltipMessage: 'Remove ${file.filename}',
                      );
                    },
                  ),
                ),
              Row(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: [
                  IconButton(
                    key: const ValueKey('chat-attach'),
                    tooltip: 'Attach file',
                    onPressed: _sending ? null : _pickAttachments,
                    icon: const Icon(Icons.attach_file),
                  ),
                  Expanded(
                    child: TextField(
                      key: const ValueKey('chat-input'),
                      controller: _text,
                      enabled: !_sending,
                      minLines: 1,
                      maxLines: 4,
                      maxLength: ChatScreen.maxTextLength,
                      textCapitalization: TextCapitalization.sentences,
                      decoration: const InputDecoration(
                        hintText: 'Write a message…',
                        counterText: '',
                        contentPadding: EdgeInsets.symmetric(
                          horizontal: 14,
                          vertical: 12,
                        ),
                      ),
                    ),
                  ),
                  const SizedBox(width: 4),
                  IconButton.filled(
                    key: const ValueKey('chat-send'),
                    tooltip: 'Send message',
                    onPressed: canSend ? _send : null,
                    icon: _sending
                        ? SizedBox(
                            width: 18,
                            height: 18,
                            child: CircularProgressIndicator(
                              strokeWidth: 2,
                              color: scheme.onPrimary,
                            ),
                          )
                        : const Icon(Icons.send),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}

const _notSent =
    'No connection. Your message was not sent; it stays here until you are '
    'online.';

bool _sameDay(DateTime a, DateTime b) =>
    a.year == b.year && a.month == b.month && a.day == b.day;

class _MessageBubble extends StatelessWidget {
  const _MessageBubble({
    required this.message,
    required this.own,
    required this.openingAttachmentId,
    required this.onOpenAttachment,
  });

  final ChatMessage message;
  final bool own;
  final String? openingAttachmentId;
  final ValueChanged<ChatAttachment> onOpenAttachment;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final foreground = own ? scheme.onPrimary : scheme.onSurface;
    final metaColor = foreground.withValues(alpha: 0.75);

    return Align(
      alignment: own ? Alignment.centerRight : Alignment.centerLeft,
      child: ConstrainedBox(
        constraints: BoxConstraints(
          maxWidth: MediaQuery.sizeOf(context).width * 0.8,
        ),
        child: Container(
          margin: const EdgeInsets.symmetric(vertical: 4),
          padding: const EdgeInsets.fromLTRB(12, 10, 12, 8),
          decoration: BoxDecoration(
            color: own ? scheme.primary : scheme.surfaceContainerHighest,
            borderRadius: BorderRadius.only(
              topLeft: const Radius.circular(16),
              topRight: const Radius.circular(16),
              bottomLeft: Radius.circular(own ? 16 : 4),
              bottomRight: Radius.circular(own ? 4 : 16),
            ),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              if (message.text.isNotEmpty)
                Text(
                  message.text,
                  style: theme.textTheme.bodyMedium?.copyWith(
                    color: foreground,
                    height: 1.35,
                  ),
                ),
              for (final attachment in message.attachments)
                Padding(
                  padding: EdgeInsets.only(
                    top: message.text.isNotEmpty ? 8 : 0,
                  ),
                  child: _AttachmentChip(
                    attachment: attachment,
                    own: own,
                    opening: openingAttachmentId == attachment.id,
                    onTap: () => onOpenAttachment(attachment),
                  ),
                ),
              const SizedBox(height: 4),
              Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    formatTime(message.createdAt),
                    style: theme.textTheme.labelSmall?.copyWith(
                      color: metaColor,
                    ),
                  ),
                  if (!own && message.unread) ...[
                    const SizedBox(width: 6),
                    Text(
                      'New',
                      style: theme.textTheme.labelSmall?.copyWith(
                        color: metaColor,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ],
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _AttachmentChip extends StatelessWidget {
  const _AttachmentChip({
    required this.attachment,
    required this.own,
    required this.opening,
    required this.onTap,
  });

  final ChatAttachment attachment;
  final bool own;
  final bool opening;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final foreground = own ? scheme.onPrimary : scheme.onSurface;

    return Material(
      color: Colors.transparent,
      child: InkWell(
        key: ValueKey('attachment-${attachment.id}'),
        onTap: opening ? null : onTap,
        borderRadius: BorderRadius.circular(10),
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
          decoration: BoxDecoration(
            color: foreground.withValues(alpha: 0.12),
            borderRadius: BorderRadius.circular(10),
          ),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              if (opening)
                SizedBox(
                  width: 18,
                  height: 18,
                  child: CircularProgressIndicator(
                    strokeWidth: 2,
                    color: foreground,
                  ),
                )
              else
                Icon(
                  attachment.isImage
                      ? Icons.image_outlined
                      : Icons.picture_as_pdf_outlined,
                  size: 20,
                  color: foreground,
                ),
              const SizedBox(width: 8),
              Flexible(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      attachment.filename,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: foreground,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                    Text(
                      formatSize(attachment.size),
                      style: theme.textTheme.labelSmall?.copyWith(
                        color: foreground.withValues(alpha: 0.75),
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
