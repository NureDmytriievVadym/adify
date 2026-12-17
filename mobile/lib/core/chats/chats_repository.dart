import 'dart:typed_data';

import 'package:http/http.dart' as http;

import '../api/api_client.dart';
import '../api/api_exception.dart';
import '../offline/offline_cache.dart';
import 'chat.dart';

/// A file chosen on the device, ready to upload.
class OutgoingAttachment {
  const OutgoingAttachment({required this.filename, required this.bytes});

  final String filename;
  final Uint8List bytes;
}

abstract interface class ChatsRepository {
  Future<List<Chat>> chats();

  /// The conversations saved on the device, or `null` when there are none.
  Future<Saved<List<Chat>>?> savedChats();

  Future<UnreadSummary> unreadSummary();

  Future<UnreadSummary?> savedUnreadSummary();

  Future<ChatThread> thread(String chatId);

  Future<Saved<ChatThread>?> savedThread(String chatId);

  /// Saves the threads of [chats] that are missing on the device or have
  /// messages it does not have yet, so that chats open offline without having
  /// been opened before. Failures are silent.
  Future<void> saveThreads(List<Chat> chats, {UnreadSummary? unread});

  Future<ChatMessage> sendText(String chatId, String text);

  Future<ChatMessage> sendWithAttachments(
    String chatId, {
    required String text,
    required List<OutgoingAttachment> files,
  });

  Future<void> markRead(String chatId, List<String> messageIds);

  Future<Uint8List> attachmentBytes(String chatId, String attachmentId);

  Future<Chat> startChat(String listingId);
}

class ApiChatsRepository implements ChatsRepository {
  ApiChatsRepository({required this.api, this.offline});

  /// How many threads [saveThreads] looks at, newest chats first. Any other
  /// thread is saved when it is opened.
  static const int maxSavedAhead = 50;

  static const String _chatsKey = 'chats';
  static const String _unreadKey = 'chats-unread';
  static const String _threadPrefix = 'chat-thread-';

  final ApiClient api;
  final OfflineCache? offline;

  bool _savingThreads = false;

  int get _session => offline?.session ?? 0;

  @override
  Future<List<Chat>> chats() async {
    final session = _session;
    final items = await api.getJsonList('/chats');
    final chats = _decodeChats(items);
    await offline?.write(session, _chatsKey, items);
    await offline?.retain(session, _threadPrefix, {
      for (final chat in chats) chat.id,
    });
    return chats;
  }

  @override
  Future<Saved<List<Chat>>?> savedChats() async =>
      offline?.read(_chatsKey, _decodeChats);

  @override
  Future<UnreadSummary> unreadSummary() async {
    final session = _session;
    final json = await api.getJson('/chats/unread-count');
    await offline?.write(session, _unreadKey, json);
    return UnreadSummary.fromJson(json);
  }

  @override
  Future<UnreadSummary?> savedUnreadSummary() async {
    final saved = await offline?.read(
      _unreadKey,
      (data) => UnreadSummary.fromJson(data as Map<String, dynamic>),
    );
    return saved?.value;
  }

  @override
  Future<ChatThread> thread(String chatId) async {
    final session = _session;
    final key = '$_threadPrefix$chatId';
    try {
      final json = await api.getJson('/chats/$chatId');
      final thread = _decodeThread(json);
      await offline?.write(session, key, json);
      return thread;
    } on ApiException catch (error) {
      if (error.isGone) await offline?.delete(session, key);
      rethrow;
    }
  }

  @override
  Future<Saved<ChatThread>?> savedThread(String chatId) async =>
      offline?.read('$_threadPrefix$chatId', _decodeThread);

  @override
  Future<void> saveThreads(List<Chat> chats, {UnreadSummary? unread}) async {
    if (offline == null || _savingThreads) return;
    _savingThreads = true;
    try {
      for (final chat in chats.take(maxSavedAhead)) {
        final saved = await savedThread(chat.id);
        if (saved != null && (unread == null || _hasUnread(saved, unread))) {
          continue;
        }
        try {
          await thread(chat.id);
        } on ApiException catch (error) {
          // Without a server the next ones would fail as well.
          if (error.isTemporary || error.isUnauthorized) return;
        }
      }
    } on FormatException {
      // Opening the chat reports an unreadable answer; saving ahead does not.
    } finally {
      _savingThreads = false;
    }
  }

  /// Whether the copy already has the unread messages the server counts.
  static bool _hasUnread(Saved<ChatThread> saved, UnreadSummary unread) {
    final thread = saved.value;
    final count = thread.messages.where((message) => message.unread).length;
    return count == unread.forChat(thread.chat.id);
  }

  @override
  Future<ChatMessage> sendText(String chatId, String text) async {
    final session = _session;
    final json = await api.postJson(
      '/chats/$chatId/messages',
      body: {'text': text},
    );
    await _appendToSaved(session, chatId, json);
    return ChatMessage.fromJson(json);
  }

  @override
  Future<ChatMessage> sendWithAttachments(
    String chatId, {
    required String text,
    required List<OutgoingAttachment> files,
  }) async {
    final session = _session;
    final json = await api.postMultipart(
      '/chats/$chatId/messages/with-attachments',
      fields: {'text': text},
      files: [
        for (final file in files)
          http.MultipartFile.fromBytes(
            'files',
            file.bytes,
            filename: file.filename,
          ),
      ],
    );
    await _appendToSaved(session, chatId, json);
    return ChatMessage.fromJson(json);
  }

  @override
  Future<void> markRead(String chatId, List<String> messageIds) async {
    final session = _session;
    await api.send(
      'POST',
      '/chats/$chatId/read',
      body: {'message_ids': messageIds},
    );
    final read = messageIds.toSet();
    await _updateSavedMessages(
      session,
      chatId,
      (messages) => [
        for (final message in messages)
          message is Map<String, dynamic> && read.contains(message['id'])
              ? {...message, 'unread': false}
              : message,
      ],
    );
  }

  Future<void> _appendToSaved(
    int session,
    String chatId,
    Map<String, dynamic> message,
  ) => _updateSavedMessages(
    session,
    chatId,
    (messages) => [
      for (final other in messages)
        if (other is! Map || other['id'] != message['id']) other,
      message,
    ],
  );

  Future<void> _updateSavedMessages(
    int session,
    String chatId,
    List<dynamic> Function(List<dynamic> messages) change,
  ) async {
    await offline?.update(session, '$_threadPrefix$chatId', (data) {
      if (data is! Map<String, dynamic>) return data;
      final messages = data['messages'];
      return {...data, 'messages': change(messages is List ? messages : [])};
    });
  }

  @override
  Future<Uint8List> attachmentBytes(String chatId, String attachmentId) =>
      api.getBytes('/chats/$chatId/attachments/$attachmentId');

  @override
  Future<Chat> startChat(String listingId) async =>
      Chat.fromJson(await api.postJson('/listings/$listingId/chats'));
}

List<Chat> _decodeChats(Object? data) => (data as List<dynamic>)
    .whereType<Map<String, dynamic>>()
    .map(Chat.fromJson)
    .toList(growable: false);

ChatThread _decodeThread(Object? data) {
  final json = data as Map<String, dynamic>;
  final messages = json['messages'];
  return ChatThread(
    chat: Chat.fromJson(json),
    messages: messages is List
        ? messages
              .whereType<Map<String, dynamic>>()
              .map(ChatMessage.fromJson)
              .toList(growable: false)
        : const [],
  );
}
