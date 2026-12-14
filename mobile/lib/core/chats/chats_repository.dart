import 'dart:typed_data';

import 'package:http/http.dart' as http;

import '../api/api_client.dart';
import 'chat.dart';

/// A file chosen on the device, ready to upload.
class OutgoingAttachment {
  const OutgoingAttachment({required this.filename, required this.bytes});

  final String filename;
  final Uint8List bytes;
}

abstract interface class ChatsRepository {
  Future<List<Chat>> chats();

  Future<UnreadSummary> unreadSummary();

  Future<ChatThread> thread(String chatId);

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
  ApiChatsRepository({required this.api});

  final ApiClient api;

  @override
  Future<List<Chat>> chats() async {
    final items = await api.getJsonList('/chats');
    return items
        .whereType<Map<String, dynamic>>()
        .map(Chat.fromJson)
        .toList(growable: false);
  }

  @override
  Future<UnreadSummary> unreadSummary() async =>
      UnreadSummary.fromJson(await api.getJson('/chats/unread-count'));

  @override
  Future<ChatThread> thread(String chatId) async {
    final json = await api.getJson('/chats/$chatId');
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

  @override
  Future<ChatMessage> sendText(String chatId, String text) async =>
      ChatMessage.fromJson(
        await api.postJson('/chats/$chatId/messages', body: {'text': text}),
      );

  @override
  Future<ChatMessage> sendWithAttachments(
    String chatId, {
    required String text,
    required List<OutgoingAttachment> files,
  }) async {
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
    return ChatMessage.fromJson(json);
  }

  @override
  Future<void> markRead(String chatId, List<String> messageIds) async {
    await api.send(
      'POST',
      '/chats/$chatId/read',
      body: {'message_ids': messageIds},
    );
  }

  @override
  Future<Uint8List> attachmentBytes(String chatId, String attachmentId) =>
      api.getBytes('/chats/$chatId/attachments/$attachmentId');

  @override
  Future<Chat> startChat(String listingId) async =>
      Chat.fromJson(await api.postJson('/listings/$listingId/chats'));
}
